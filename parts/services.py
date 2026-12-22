"""Rules for categories, part numbers and part approval."""

import re

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from parts import parameters
from parts.models import Category, NumberReservation, Part, PartRevision, format_kpn

State = PartRevision.State
LARGEST_NUMBER = 999_999


class Outdated(ValidationError):
    """Somebody else changed the record since the user opened it."""

    def __init__(self):
        super().__init__("Someone changed this in the meantime. Check the current content first.")


# --- Categories and reserved numbers ---------------------------------------


def _lock_category(category):
    """Everything that hands out or reserves numbers holds this lock."""
    return Category.objects.select_for_update().get(pk=category.pk)


def _category_state(category):
    return {
        "name": category.name,
        "description": category.description,
        "active": category.active,
    }


@transaction.atomic
def create_category(actor, *, code, name, description="", active=True):
    require(actor, Privilege.CATEGORY_MANAGE)
    category = Category(code=code, name=name, description=description, active=active)
    category.full_clean()
    category.save()
    record(actor, "category.created", category, after=_category_state(category))
    return category


@transaction.atomic
def update_category(actor, category, *, name, description, active):
    require(actor, Privilege.CATEGORY_MANAGE)
    category = _lock_category(category)
    before = _category_state(category)
    category.name, category.description, category.active = name, description, active
    category.full_clean()
    category.save()
    after = _category_state(category)
    if before != after:
        record(actor, "category.changed", category, before=before, after=after)
    return category


@transaction.atomic
def reserve_numbers(actor, category, *, first, last, reason):
    """Keep a range for existing part numbers."""
    require(actor, Privilege.KPN_MANAGE)
    category = _lock_category(category)
    if last > LARGEST_NUMBER:
        raise ValidationError(f"The largest possible number is {LARGEST_NUMBER}.")
    reservation = NumberReservation(category=category, first=first, last=last, reason=reason)
    if last < first:
        raise ValidationError("The last number must not be smaller than the first.")
    reservation.full_clean()
    other = category.reservations.filter(first__lte=last, last__gte=first).first()
    if other:
        raise ValidationError(f"This overlaps the reserved range {other}.")
    used = category.parts.filter(number__range=(first, last)).order_by("number").first()
    if used:
        raise ValidationError(f"{used.kpn} is already in use. Reserve a range without it.")
    reservation.save()
    record(actor, "numbers.reserved", reservation, reason=reason)
    return reservation


@transaction.atomic
def close_reservation(actor, reservation):
    """End the migration for this range. Its unused numbers stay blocked."""
    require(actor, Privilege.KPN_MANAGE)
    _lock_category(reservation.category)
    reservation = NumberReservation.objects.get(pk=reservation.pk)
    if reservation.closed_at is None:
        reservation.closed_at = timezone.now()
        reservation.save(update_fields=["closed_at"])
        record(actor, "numbers.closed", reservation)
    return reservation


@transaction.atomic
def delete_reservation(actor, reservation):
    """Undo a reservation that was never used."""
    require(actor, Privilege.KPN_MANAGE)
    category = _lock_category(reservation.category)
    used = category.parts.filter(number__range=(reservation.first, reservation.last))
    if used.exists():
        raise ValidationError("Numbers in this range are in use. Close the range instead.")
    record(actor, "numbers.released", reservation, reason=f"Was reserved for: {reservation.reason}")
    reservation.delete()


def next_free_number(category):
    """The number the next new part would get."""
    number = category.next_number
    for reservation in category.reservations.order_by("first"):
        if reservation.first <= number <= reservation.last:
            number = reservation.last + 1
    return number


# --- Creating parts --------------------------------------------------------


@transaction.atomic
def create_part(actor, category, *, description, notes="", values=None):
    """Create a part with the next free number and a first draft."""
    require(actor, Privilege.PART_DRAFT)
    category = _lock_category(category)
    if not category.active:
        raise ValidationError("This category accepts no new parts.")
    number = next_free_number(category)
    if number > LARGEST_NUMBER:
        raise ValidationError("This category has no numbers left.")
    category.next_number = number + 1
    category.save(update_fields=["next_number"])
    return _create(actor, category, number, Part.Origin.AUTOMATIC, description, notes, values)


@transaction.atomic
def create_existing_part(actor, kpn, *, description, notes="", values=None):
    """Enter a part that already has a number. The number must be reserved."""
    require(actor, Privilege.PART_DRAFT)
    require(actor, Privilege.IMPORT_RUN)
    kpn = kpn.strip()
    match = re.fullmatch(r"([0-9]{4})-([0-9]{3,6})", kpn)
    if not match or format_kpn(match[1], int(match[2])) != kpn:
        raise ValidationError("Write the part number like 1102-001.")
    category = Category.objects.select_for_update().filter(code=match[1]).first()
    if category is None:
        raise ValidationError(f"There is no category {match[1]}.")
    number = int(match[2])
    if category.parts.filter(number=number).exists():
        raise ValidationError(f"{kpn} already exists.")
    reserved = category.reservations.filter(first__lte=number, last__gte=number).first()
    if reserved is None:
        raise ValidationError(f"{kpn} is not in a range reserved for existing numbers.")
    if reserved.closed_at:
        raise ValidationError(f"The reserved range {reserved} is closed.")
    return _create(actor, category, number, Part.Origin.EXISTING, description, notes, values)


def _create(actor, category, number, origin, description, notes, values):
    kpn = format_kpn(category.code, number)
    part = Part.objects.create(
        kpn=kpn, category=category, number=number, origin=origin, created_by=actor
    )
    revision = PartRevision(part=part, revision=1, description=description, notes=notes)
    _save_revision(actor, revision)
    parameters.set_values(revision, values or {})
    record(actor, "part.created", part, after={"origin": origin.label, **_content(revision)})
    return part


# --- Revisions and approval ------------------------------------------------


def _content(revision):
    return {
        "revision": revision.revision,
        "description": revision.description,
        "notes": revision.notes,
        **parameters.shown_values(revision),
    }


def _save_revision(actor, revision):
    revision.full_clean()
    revision.save()
    revision.editors.add(actor)


def _lock_revision(revision, version, *states):
    # The part is locked first everywhere, so two actions cannot block each other.
    Part.objects.select_for_update().get(pk=revision.part_id)
    revision = PartRevision.objects.select_related("part").get(pk=revision.pk)
    if revision.version != version or revision.state not in states:
        raise Outdated()
    revision.version += 1
    return revision


@transaction.atomic
def start_revision(actor, part, *, change_reason):
    """Open a draft that begins as a copy of the approved content."""
    require(actor, Privilege.PART_DRAFT)
    part = Part.objects.select_for_update().get(pk=part.pk)
    if not change_reason.strip():
        raise ValidationError("Say why the part needs a new revision.")
    if part.revisions.filter(state__in=PartRevision.OPEN).exists():
        raise ValidationError("This part already has an open revision.")
    latest = part.revisions.first()
    source = part.current or latest
    revision = PartRevision(
        part=part,
        revision=latest.revision + 1,
        description=source.description,
        notes=source.notes,
        change_reason=change_reason,
    )
    _save_revision(actor, revision)
    parameters.copy_values(source, revision)
    record(actor, "revision.started", revision, after=_content(revision), reason=change_reason)
    return revision


@transaction.atomic
def edit_draft(actor, revision, version, *, description, notes, values=None, change_reason=None):
    require(actor, Privilege.PART_DRAFT)
    revision = _lock_revision(revision, version, State.DRAFT)
    before, old_reason = _content(revision), revision.change_reason
    revision.description, revision.notes = description, notes
    if change_reason is not None:
        if not change_reason.strip():
            raise ValidationError("Say why the part needs a new revision.")
        revision.change_reason = change_reason
    _save_revision(actor, revision)
    parameters.set_values(revision, values or {})
    after, reason = _content(revision), revision.change_reason
    if before != after or reason != old_reason:
        record(actor, "revision.edited", revision, before=before, after=after, reason=reason)
    return revision


@transaction.atomic
def change_part(actor, part, source, version, **content):
    """Save the edit page. An approved part gets its new revision only here.

    The source is the revision that the page showed: the draft, or the approved content.
    """
    require(actor, Privilege.PART_DRAFT)
    part = Part.objects.select_for_update().get(pk=part.pk)
    shown = editable(part)
    if shown.pk != source or shown.version != version:
        raise Outdated()
    if shown.state == State.DRAFT:
        revision = edit_draft(actor, shown, version, **content)
    else:
        reason = content.get("change_reason") or ""
        revision = start_revision(actor, part, change_reason=reason)
        revision = edit_draft(actor, revision, revision.version, **content)
        if _content(revision) | {"revision": 0} == _content(shown) | {"revision": 0}:
            raise ValidationError("Nothing was changed.")
    return revision


def editable(part):
    """What the edit page starts from: the draft, else the approved or the latest content."""
    draft = part.revisions.filter(state__in=PartRevision.OPEN).first()
    return draft or part.current or part.revisions.first()


@transaction.atomic
def submit(actor, revision, version):
    require(actor, Privilege.PART_SUBMIT)
    revision = _lock_revision(revision, version, State.DRAFT)
    parameters.check_complete(revision)
    revision.state, revision.submitted_at = State.IN_REVIEW, timezone.now()
    revision.save()
    record(actor, "revision.submitted", revision)
    return revision


@transaction.atomic
def withdraw(actor, revision, version, *, note):
    """Give up an open revision. The part keeps its number and approved content.

    MPNs that were waiting for a part's first approval are given up too.
    """
    from sources.services import withdraw_with  # it imports this module

    require(actor, Privilege.PART_DRAFT)
    if not note.strip():
        raise ValidationError("Say why it is withdrawn.")
    revision = _lock_revision(revision, version, *PartRevision.OPEN)
    revision.state, revision.decision_note = State.WITHDRAWN, note
    revision.save()
    record(actor, "revision.withdrawn", revision, reason=note)
    if revision.part.current is None:
        withdraw_with(actor, revision, note)
    return revision


@transaction.atomic
def take_back(actor, revision, version):
    """Continue working on something that was already sent."""
    require(actor, Privilege.PART_DRAFT)
    revision = _lock_revision(revision, version, State.IN_REVIEW)
    revision.state = State.DRAFT
    revision.save()
    record(actor, "revision.taken_back", revision)
    return revision


def _use_state(part):
    return {
        "do_not_use": "Yes" if part.do_not_use else "No",
        "replaced_by": str(part.replaced_by or ""),
    }


def _set_use(actor, part, action, *, do_not_use, replaced_by, reason):
    if not reason.strip():
        raise ValidationError("Say why.")
    before, earlier = _use_state(part), part.do_not_use_reason
    part.do_not_use, part.replaced_by = do_not_use, replaced_by
    part.do_not_use_reason = reason.strip() if do_not_use else ""
    part.full_clean(exclude=["current"])
    part.save()
    if (before, earlier) != (_use_state(part), part.do_not_use_reason):
        record(actor, action, part, before=before, after=_use_state(part), reason=reason.strip())
    return part


@transaction.atomic
def stop_using(actor, part, *, reason, replaced_by=""):
    """Warn against a part, and name the KPN to use instead if there is one."""
    require(actor, Privilege.PART_DRAFT)
    kpn = replaced_by.strip()
    # Both are locked, so two parts cannot replace each other.
    both = Part.objects.select_for_update().filter(Q(pk=part.pk) | Q(kpn=kpn)).order_by("pk")
    found = {item.kpn: item for item in both}
    other = found.get(kpn)
    if kpn:
        if other is None:
            raise ValidationError(f"There is no part {kpn}.")
        if other.pk == part.pk:
            raise ValidationError("A part cannot replace itself.")
        if other.do_not_use:
            raise ValidationError(f"{kpn} is itself marked as do not use.")
        if other.current_id is None:
            raise ValidationError(f"{kpn} is not approved yet.")
    part = found[part.kpn]
    return _set_use(
        actor, part, "part.do_not_use", do_not_use=True, replaced_by=other, reason=reason
    )


@transaction.atomic
def use_again(actor, part, *, reason):
    require(actor, Privilege.PART_DRAFT)
    part = Part.objects.select_for_update().get(pk=part.pk)
    return _set_use(
        actor, part, "part.use_again", do_not_use=False, replaced_by=None, reason=reason
    )


def new_mpns(part):
    """MPNs whose use is approved together with the revision that is in review."""
    return part.sources.filter(state="proposed")


def _own_work(actor, revision):
    return not settings.ALLOW_SELF_APPROVAL and revision.editors.filter(pk=actor.pk).exists()


def may_return(actor, revision):
    return Privilege.PART_APPROVE in actor.privileges and not _own_work(actor, revision)


def why_not(actor, revision):
    """The reason why this person may not approve the revision, or nothing."""
    if Privilege.PART_APPROVE not in actor.privileges:
        return "You may not approve parts."
    if _own_work(actor, revision):
        return "You worked on this revision, so someone else must approve it."
    mpns = new_mpns(revision.part)
    if mpns.exists() and Privilege.SOURCE_APPROVE not in actor.privileges:
        return "It uses new MPNs, which you may not approve."
    # Only possible for proposals from before MPNs were approved on their own.
    if early := mpns.exclude(manufacturer_part__state="approved").first():
        return f"{early.manufacturer_part} is not approved yet. Approve the MPN itself first."
    if not settings.ALLOW_SELF_APPROVAL and mpns.filter(proposed_by=actor).exists():
        return "You proposed one of its MPNs, so someone else must approve it."
    return ""


def _decide(actor, revision, version, note):
    require(actor, Privilege.PART_APPROVE)
    revision = _lock_revision(revision, version, State.IN_REVIEW)
    if not may_return(actor, revision):
        raise PermissionDenied("You worked on this revision. Someone else must decide.")
    revision.decided_by, revision.decided_at = actor, timezone.now()
    revision.decision_note = note
    return revision


@transaction.atomic
def approve(actor, revision, version, *, note=""):
    """Also approves the MPNs that were proposed for the part."""
    from sources.services import approve_with  # it imports this module

    revision = _decide(actor, revision, version, note)
    if reason := why_not(actor, revision):
        raise PermissionDenied(reason)
    part = revision.part
    before = _content(part.current) if part.current else None
    revision.state = State.APPROVED
    revision.save()
    part.current = revision
    part.save(update_fields=["current"])
    record(
        actor,
        "revision.approved",
        revision,
        before=before,
        after=_content(revision),
        reason=note,
    )
    approve_with(actor, revision)
    return revision


@transaction.atomic
def return_for_changes(actor, revision, version, *, note):
    if not note.strip():
        raise ValidationError("Say what needs to change.")
    revision = _decide(actor, revision, version, note)
    revision.state = State.DRAFT
    revision.save()
    record(actor, "revision.returned", revision, reason=note)
    return revision
