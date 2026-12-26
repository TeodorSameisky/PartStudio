"""Organisations and how their parts get a number.

PartStudio issues numbers by the pattern of an organisation, see `patterns`. A part that already
has a number is entered with it, whatever it looks like. Every number exists only once in all
organisations.

There is no counter: parts are never deleted, so the next number follows the highest existing
one. Numbers in reserved ranges do not count. Everything that issues or reserves numbers locks
the organisation first.
"""

from collections import Counter, defaultdict
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import CharField, F, Func, QuerySet, Value
from django.db.models.functions import Upper
from django.utils import timezone

from partstudio.core.errors import Conflict, Invalid
from partstudio.core.models import lock
from partstudio.core.text import one_line
from partstudio.domain.parts.models import (
    Category,
    NumberReservation,
    Organisation,
    Part,
    PartOrigin,
)
from partstudio.domain.parts.patterns import CATEGORY, LARGEST_NUMBER, check_pattern, read, write
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

LONGEST_KPN = 60
NOT_NUMBERS = {"new"}  # /parts/new is the form for a new part
NOT_IN_NAMES = '/%:$?*|<>"\\'  # KiCad writes _ for each of them in the name of a component


def as_name(kpn: str) -> str:
    """The number as the name of a component: `C0805-1U/25` is C0805-1U_25 there."""
    return kpn.translate(str.maketrans(NOT_IN_NAMES, "_" * len(NOT_IN_NAMES)))


# --- Organisations ---------------------------------------------------------


def _state(organisation: Organisation) -> dict[str, Any]:
    return {
        "name": organisation.name,
        "pattern": organisation.pattern,
        "takes_existing_numbers": organisation.takes_existing,
    }


@transaction.atomic
def save_organisation(
    actor: User,
    organisation: Organisation | None = None,
    *,
    name: str,
    pattern: str = "",
    takes_existing: bool = False,
) -> Organisation:
    """Create or change an organisation. The numbers of its parts stay as they are.

    One that neither issues numbers nor takes existing ones accepts no new parts.
    """
    require(actor, Privilege.KPN_MANAGE)
    before = None
    if organisation:
        organisation = lock(organisation)
        before = _state(organisation)
    else:
        organisation = Organisation()
    organisation.name, organisation.pattern = name.strip(), check_pattern(pattern)
    organisation.takes_existing = takes_existing
    organisation.save_checked()
    if before is None:
        record(actor, "organisation.created", organisation, after=_state(organisation))
    else:
        record_change(actor, "organisation.changed", organisation, before, _state(organisation))
    return organisation


# --- Issuing numbers -------------------------------------------------------


def _numbered_apart(organisation: Organisation, category: Category | None) -> Category | None:
    """The category, if the numbers of each category are counted apart."""
    return category if CATEGORY in organisation.pattern else None


def ranges_of(organisation: Organisation, category: Category | None) -> QuerySet[NumberReservation]:
    """What is reserved among the numbers that PartStudio issues for this category."""
    return organisation.reservations.filter(
        pattern=organisation.pattern, category=_numbered_apart(organisation, category)
    )


def used_numbers(
    organisation: Organisation, category: Category | None
) -> dict[int, tuple[str, PartOrigin]]:
    """The running numbers of existing parts, with their part number and where it comes from."""
    category = _numbered_apart(organisation, category)
    parts = organisation.parts.order_by()
    if category:
        parts = parts.filter(category=category)
    found = {}
    for kpn, origin in parts.values_list("kpn", "origin"):
        numbered = read(organisation.pattern, kpn)
        if numbered and numbered.code == (category.code if category else ""):
            found[numbered.number] = (kpn, PartOrigin(origin))
    return found


def parts_in_ranges(organisation: Organisation) -> dict[UUID, int]:
    """How many parts have a number from each reserved range."""
    ranges = defaultdict(list)
    for one in organisation.reservations.select_related("category"):
        ranges[one.pattern].append(one)
    found: Counter[UUID] = Counter()
    kpns = organisation.parts.order_by().values_list("kpn", flat=True) if ranges else []
    for kpn in kpns:
        for pattern, reserved in ranges.items():
            if numbered := read(pattern, kpn):
                found.update(
                    one.pk
                    for one in reserved
                    if one.first <= numbered.number <= one.last
                    and numbered.code == (one.category.code if one.category else "")
                )
    return found


def next_kpn(organisation: Organisation, category: Category) -> str:
    """The number that the next new part gets, or nothing if PartStudio issues none."""
    if not organisation.pattern:
        return ""
    ranges = sorted(ranges_of(organisation, category).values_list("first", "last"))
    used = used_numbers(organisation, category)
    free = (n for n in used if not any(first <= n <= last for first, last in ranges))
    number = max(free, default=0) + 1
    while True:
        for first, last in ranges:
            if first <= number <= last:
                number = last + 1
        kpn = write(organisation.pattern, category.code, number)
        if not Part.objects.filter(kpn__iexact=kpn).exists():  # in another organisation
            break
        number += 1
    if number > LARGEST_NUMBER:
        raise Conflict("There are no numbers left.")
    return kpn


def issue_number(organisation: Organisation, category: Category) -> str:
    """The number for a new part. Create the part in the same transaction."""
    organisation, category = lock(organisation), lock(category)
    if not organisation.pattern:
        if not organisation.takes_existing:
            raise _closed(organisation)
        text = f"Enter the number. PartStudio issues none for {organisation}."
        raise Invalid(fields={"kpn": text})
    if not category.active:
        raise Conflict("This category accepts no new parts.")
    return next_kpn(organisation, category)


# --- Numbers that people enter ---------------------------------------------


def accept_number(
    organisation: Organisation, category: Category, text: str, *, of: Part | None = None
) -> str:
    """Check a number that already exists outside PartStudio, for a new part or for this one.

    It can have any form. If it looks like the numbers that PartStudio issues, it must be
    reserved, because another part could get it otherwise.
    """
    organisation, category = lock(organisation), lock(category)
    kpn = one_line(text)
    if not kpn:
        raise Invalid(fields={"kpn": "Enter the number of the part."})
    if len(kpn) > LONGEST_KPN:
        raise Invalid(fields={"kpn": f"Use at most {LONGEST_KPN} characters."})
    readable = kpn.isprintable() and any(letter.isalnum() for letter in kpn)
    if not readable or kpn.casefold() in NOT_NUMBERS:
        raise Invalid(fields={"kpn": "This is not a part number."})
    kpn = _like_issued(organisation, category, kpn) or _in_other_form(
        organisation, category, kpn, of
    )
    known = Part.objects.filter(kpn__iexact=kpn).select_related("organisation").first()
    if known and known != of:
        text = f"{known.kpn} already exists. It is a part of {known.organisation}."
        raise Invalid(fields={"kpn": text})
    if similar := _with_same_name(kpn, of):
        text = f"This is too similar to {similar}: both are called {as_name(kpn)} in KiCad."
        raise Invalid(fields={"kpn": text})
    return kpn


def _with_same_name(kpn: str, of: Part | None) -> Part | None:
    """Another part that a tool could not tell from this one, such as A_1 and A/1."""
    name = as_name(kpn)
    if "_" not in name:
        return None
    replaced = Value("_" * len(NOT_IN_NAMES))
    same = Func(F("kpn"), Value(NOT_IN_NAMES), replaced, function="TRANSLATE")
    named = Part.objects.alias(name=Upper(same, output_field=CharField()))
    found = named.filter(name=Upper(Value(name)))
    return (found.exclude(pk=of.pk) if of else found).first()


def _like_issued(organisation: Organisation, category: Category, kpn: str) -> str:
    """The number, if it looks like those that PartStudio issues. Then it must be reserved."""
    found = read(organisation.pattern, kpn)
    if found is None or found.number == 0:
        return ""
    written = write(organisation.pattern, found.code, found.number)
    if written.casefold() != kpn.casefold():
        return ""  # 1102-1 is not 1102-001
    if found.code not in ("", category.code):
        other = Category.objects.filter(code=found.code).first()
        if other is None:
            return ""
        raise Invalid(fields={"kpn": f"This is a number for the category {other}."})
    reserved = (
        ranges_of(organisation, category)
        .filter(first__lte=found.number, last__gte=found.number)
        .first()
    )
    if reserved is None:
        text = f"{written} is not in a range reserved for existing numbers."
        raise Invalid(fields={"kpn": text})
    if reserved.closed_at:
        raise Invalid(fields={"kpn": f"The reserved range {reserved} is closed."})
    return written


def _in_other_form(
    organisation: Organisation, category: Category, kpn: str, of: Part | None
) -> str:
    if not organisation.takes_existing:
        if not organisation.pattern:
            raise _closed(organisation)
        example = write(organisation.pattern, category.code, 1)
        raise Invalid(fields={"kpn": f"Write the number like {example}."})
    if not category.active and (of is None or of.category != category):
        raise Conflict("This category accepts no new parts.")
    return kpn


def _closed(organisation: Organisation) -> Conflict:
    return Conflict(f"{organisation} accepts no new parts.")


# --- Reserved numbers ------------------------------------------------------


@transaction.atomic
def reserve_numbers(
    actor: User,
    organisation: Organisation,
    category: Category | None = None,
    *,
    first: int,
    last: int,
    reason: str,
) -> NumberReservation:
    """Keep a range for parts that already have a number. Automatic numbering skips it."""
    require(actor, Privilege.KPN_MANAGE)
    organisation = lock(organisation)
    if not organisation.pattern:
        raise Conflict(f"PartStudio issues no numbers for {organisation}, so none are reserved.")
    if category is None and CATEGORY in organisation.pattern:
        raise Invalid(fields={"category": "Choose the category of the numbers."})
    if last > LARGEST_NUMBER:
        raise Invalid(fields={"last": f"The largest possible number is {LARGEST_NUMBER}."})
    if last < first:
        raise Invalid(fields={"last": "The last number must not be smaller than the first."})
    other = ranges_of(organisation, category).filter(first__lte=last, last__gte=first).first()
    if other:
        raise Conflict(f"This overlaps the reserved range {other}.")
    for number, (kpn, origin) in sorted(used_numbers(organisation, category).items()):
        if first <= number <= last and origin == PartOrigin.AUTOMATIC:
            raise Conflict(f"{kpn} is already in use. Reserve a range without it.")
    reservation = NumberReservation(
        organisation=organisation,
        category=_numbered_apart(organisation, category),
        pattern=organisation.pattern,
        first=first,
        last=last,
        reason=reason.strip(),
    ).save_checked()
    record(actor, "reservation.created", reservation, reason=reservation.reason)
    return reservation


@transaction.atomic
def close_reservation(actor: User, reservation: NumberReservation) -> NumberReservation:
    """Take no more numbers from this range. Those that were not used stay blocked."""
    require(actor, Privilege.KPN_MANAGE)
    lock(reservation.organisation)
    reservation = lock(reservation)
    if reservation.closed_at is None:
        reservation.closed_at = timezone.now()
        reservation.save(update_fields=["closed_at"])
        record(actor, "reservation.closed", reservation)
    return reservation


@transaction.atomic
def delete_reservation(actor: User, reservation: NumberReservation) -> None:
    """Undo a reservation that was never used."""
    require(actor, Privilege.KPN_MANAGE)
    lock(reservation.organisation)
    reservation = lock(reservation)
    if parts_in_ranges(reservation.organisation)[reservation.pk]:
        raise Conflict("Numbers in this range are in use. Close the range instead.")
    was = f"Was reserved for: {reservation.reason}"
    record(actor, "reservation.deleted", reservation, reason=was)
    reservation.delete()
