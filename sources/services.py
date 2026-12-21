"""Rules for manufacturers, MPNs, their status and their approval for a KPN."""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, Count, Q, When
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from parts.models import Part
from parts.services import Outdated
from sources.models import (
    ENDING,
    ApprovedSource,
    Manufacturer,
    ManufacturerName,
    ManufacturerPart,
    Rohs,
    Status,
    StatusRecord,
    match_key,
)

State = ApprovedSource.State
CHECK_AFTER = timedelta(days=365)


class NeedsConfirmation(ValidationError):
    """Probably a mistake, but the user may insist."""


def _need_reason(reason):
    if not reason.strip():
        raise ValidationError("Say why you change this.")


# --- Manufacturers ---------------------------------------------------------


def find_manufacturer(name):
    found = ManufacturerName.objects.filter(key=match_key(name)).select_related("manufacturer")
    return found[0].manufacturer if found else None


def _add_name(manufacturer, name):
    key = match_key(name)
    if not key:
        raise ValidationError("A manufacturer's name needs letters or digits.")
    known = ManufacturerName.objects.filter(key=key).select_related("manufacturer").first()
    if known and known.manufacturer != manufacturer:
        raise ValidationError(f"“{name}” already means {known.manufacturer}.")
    if not known:
        entry = ManufacturerName(manufacturer=manufacturer, name=name, key=key)
        entry.full_clean()
        entry.save()


def _create_manufacturer(actor, name):
    manufacturer = Manufacturer(name=name)
    manufacturer.full_clean()
    manufacturer.save()
    _add_name(manufacturer, name)
    record(actor, "manufacturer.created", manufacturer)
    return manufacturer


@transaction.atomic
def update_manufacturer(actor, manufacturer, *, name, reason, other_name=""):
    """Rename it or add another spelling. Earlier names keep working."""
    require(actor, Privilege.SOURCE_DRAFT)
    _need_reason(reason)
    manufacturer = Manufacturer.objects.select_for_update().get(pk=manufacturer.pk)
    before = _names(manufacturer)
    manufacturer.name = name
    _add_name(manufacturer, name)
    if other_name:
        _add_name(manufacturer, other_name)
    manufacturer.full_clean()
    manufacturer.save()
    after = _names(manufacturer)
    if before != after:
        record(
            actor,
            "manufacturer.changed",
            manufacturer,
            before=before,
            after=after,
            reason=reason,
        )
    return manufacturer


def _names(manufacturer):
    names = list(manufacturer.names.values_list("name", flat=True))
    return {"name": manufacturer.name, "names": names}


# --- MPNs ------------------------------------------------------------------


def _details(item):
    return {
        "manufacturer": item.manufacturer.name,
        "mpn": item.mpn,
        "description": item.description,
        "datasheet_url": item.datasheet_url,
        "rohs": item.get_rohs_display(),
        "notes": item.notes,
    }


def _identify(actor, item, manufacturer_name, mpn, confirmed):
    """Set manufacturer and MPN. Unusual input needs a confirmation."""
    mpn = mpn.strip()
    key = match_key(mpn)
    if not key:
        raise ValidationError("The MPN needs letters or digits.")
    manufacturer = find_manufacturer(manufacturer_name)
    doubts = []
    if manufacturer is None:
        doubts.append(f"“{manufacturer_name}” is a new manufacturer. Check the spelling.")
    same = ManufacturerPart.objects.filter(key=key).exclude(pk=item.pk)
    for other in same.select_related("manufacturer"):
        if other.manufacturer == manufacturer and other.mpn == mpn:
            raise ValidationError(f"{other} already exists.")
        doubts.append(f"{other} already exists and looks similar.")
    if doubts and not confirmed:
        raise NeedsConfirmation(doubts)
    item.manufacturer = manufacturer or _create_manufacturer(actor, manufacturer_name.strip())
    item.mpn, item.key = mpn, key


@transaction.atomic
def create_mpn(
    actor,
    *,
    manufacturer,
    mpn,
    description="",
    datasheet_url="",
    rohs=Rohs.UNKNOWN,
    notes="",
    confirmed=False,
):
    require(actor, Privilege.SOURCE_DRAFT)
    item = ManufacturerPart(
        description=description,
        datasheet_url=datasheet_url,
        rohs=rohs,
        notes=notes,
        created_by=actor,
    )
    _identify(actor, item, manufacturer, mpn, confirmed)
    item.full_clean()
    item.save()
    record(actor, "mpn.created", item, after=_details(item))
    return item


@transaction.atomic
def update_mpn(
    actor,
    item,
    version,
    *,
    manufacturer,
    mpn,
    description,
    datasheet_url,
    notes,
    reason,
    rohs=None,
    confirmed=False,
):
    require(actor, Privilege.SOURCE_DRAFT)
    _need_reason(reason)
    item = _lock_mpn(item)
    if item.version != version:
        raise Outdated()
    before = _details(item)
    if find_manufacturer(manufacturer) != item.manufacturer or mpn.strip() != item.mpn:
        if item.uses.exists():
            raise ValidationError(
                "This MPN is linked to a part number, so its manufacturer and MPN are fixed."
            )
        _identify(actor, item, manufacturer, mpn, confirmed)
    item.description, item.datasheet_url, item.notes = description, datasheet_url, notes
    item.rohs = rohs or item.rohs
    after = _details(item)
    if before != after:
        item.version += 1
        item.full_clean()
        item.save()
        record(actor, "mpn.changed", item, before=before, after=after, reason=reason)
    return item


def _lock_mpn(item):
    return ManufacturerPart.objects.select_for_update().get(pk=item.pk)


@transaction.atomic
def set_status(actor, item, *, status, source, last_buy_date=None):
    """Record a status check. It counts at once for every KPN using the MPN."""
    require(actor, Privilege.SOURCE_DRAFT)
    item = _lock_mpn(item)
    if status == Status.LAST_BUY and not last_buy_date:
        raise ValidationError("Enter the last order date.")
    if status != Status.LAST_BUY:
        last_buy_date = None
    entry = StatusRecord(
        manufacturer_part=item,
        status=status,
        last_buy_date=last_buy_date,
        source=source.strip(),
        by=actor,
    )
    entry.full_clean()
    entry.save()
    before = {"status": item.get_status_display(), "last_buy_date": str(item.last_buy_date or "")}
    item.status, item.last_buy_date, item.checked_at = status, last_buy_date, entry.at
    item.save(update_fields=["status", "last_buy_date", "checked_at"])
    after = {"status": Status(status).label, "last_buy_date": str(last_buy_date or "")}
    record(actor, "mpn.status", item, before=before, after=after, reason=entry.source)
    return item


def check_due(items):
    """MPNs in use or in preparation whose status was not checked for a year."""
    old = Q(checked_at=None) | Q(checked_at__lt=timezone.now() - CHECK_AFTER)
    return items.filter(old).exclude(status=Status.OBSOLETE)


# --- Approval for a KPN ----------------------------------------------------


@transaction.atomic
def propose_source(actor, part, item, *, restriction="", reason=""):
    require(actor, Privilege.SOURCE_DRAFT)
    item = _lock_mpn(item)
    if part.sources.filter(manufacturer_part=item, state__in=ApprovedSource.OPEN).exists():
        raise ValidationError(f"{item} is already listed for {part.kpn}.")
    link = ApprovedSource(
        part=part,
        manufacturer_part=item,
        restriction=restriction.strip(),
        reason=reason.strip(),
        proposed_by=actor,
    )
    link.full_clean()
    link.save()
    record(
        actor, "source.proposed", link, after={"restriction": link.restriction}, reason=link.reason
    )
    return link


@transaction.atomic
def propose_for_parts(actor, item, kpns, *, restriction="", reason=""):
    """Propose one MPN for several KPNs: all of them or none."""
    kpns = list(dict.fromkeys(kpns))
    if not kpns:
        raise ValidationError("Enter at least one part number.")
    parts = {part.kpn: part for part in Part.objects.filter(kpn__in=kpns)}
    missing = [kpn for kpn in kpns if kpn not in parts]
    if missing:
        raise ValidationError(f"Not found: {', '.join(missing)}.")
    return [
        propose_source(actor, parts[kpn], item, restriction=restriction, reason=reason)
        for kpn in kpns
    ]


def may_decide(actor, link):
    if Privilege.SOURCE_APPROVE not in actor.privileges:
        return False
    return settings.ALLOW_SELF_APPROVAL or link.proposed_by_id != actor.pk


def _close(actor, link, expected, state, note):
    link = (
        ApprovedSource.objects.select_for_update(of=["self"])
        .select_related("part", "manufacturer_part__manufacturer")
        .get(pk=link.pk)
    )
    if link.state != expected:
        raise Outdated()
    if expected == State.PROPOSED and not may_decide(actor, link):
        raise PermissionDenied("You proposed this. Someone else must decide.")
    link.state, link.decision_note = state, note.strip()
    link.decided_by, link.decided_at = actor, timezone.now()
    link.full_clean()
    link.save()
    record(actor, f"source.{state}", link, reason=link.decision_note)
    return link


@transaction.atomic
def approve_source(actor, link, *, note=""):
    require(actor, Privilege.SOURCE_APPROVE)
    return _close(actor, link, State.PROPOSED, State.APPROVED, note)


@transaction.atomic
def reject_source(actor, link, *, note):
    require(actor, Privilege.SOURCE_APPROVE)
    if not note.strip():
        raise ValidationError("Say why it is rejected.")
    return _close(actor, link, State.PROPOSED, State.REJECTED, note)


@transaction.atomic
def remove_source(actor, link, *, note):
    """Stop using an approved MPN for this KPN. The history keeps it."""
    require(actor, Privilege.SOURCE_APPROVE)
    if not note.strip():
        raise ValidationError("Say why it is removed.")
    return _close(actor, link, State.APPROVED, State.REMOVED, note)


def parts_at_risk():
    """KPNs with an approved MPN that is being discontinued. No active MPN left comes first."""
    approved = Q(sources__state=State.APPROVED)
    return (
        Part.objects.select_related("category", "current")
        .annotate(
            active=Count(
                "sources",
                filter=approved & Q(sources__manufacturer_part__status=Status.ACTIVE),
            ),
            ending=Count(
                "sources", filter=approved & Q(sources__manufacturer_part__status__in=ENDING)
            ),
        )
        .filter(ending__gt=0)
        .order_by("active", "category__code", "number")
    )


# --- Suggestions -----------------------------------------------------------

SUGGESTIONS = 10


def suggest_mpns(part, text):
    """MPNs not listed for the part. Every word must match the MPN, maker or description."""
    words = text.split()[:8]
    if not any(match_key(word) for word in words):
        return ManufacturerPart.objects.none()
    listed = part.sources.filter(state__in=ApprovedSource.OPEN).values("manufacturer_part")
    found = ManufacturerPart.objects.exclude(pk__in=listed)
    for word in words:
        wanted = Q(description__icontains=word)
        if key := match_key(word):
            makers = ManufacturerName.objects.filter(key__contains=key).values("manufacturer")
            wanted |= Q(key__contains=key) | Q(manufacturer__in=makers)
        found = found.filter(wanted)
    first = Case(When(key__startswith=match_key(text), then=0), default=1)
    found = found.select_related("manufacturer").order_by(first, "mpn", "manufacturer__name")
    return found[:SUGGESTIONS]
