"""Rules for MPNs: entering them, their details, their status and their approval."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from partstudio.core.errors import Conflict, Invalid, NeedsConfirmation, Outdated, need_reason
from partstudio.core.models import lock
from partstudio.core.text import match_key
from partstudio.domain.manufacturers.makers import (
    create_manufacturer,
    find_manufacturer,
    similar_manufacturers,
)
from partstudio.domain.manufacturers.models import (
    ManufacturerPart,
    MpnStatus,
    Rohs,
    StatusRecord,
)
from partstudio.domain.manufacturers.signals import mpn_discarding
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import begin
from partstudio.platform.reviews.workflow import Workflow, contribute

CHECK_AFTER = timedelta(days=365)


class MpnWorkflow(Workflow[ManufacturerPart]):
    model = ManufacturerPart
    view, edit = Privilege.PART_VIEW, Privilege.SOURCE_DRAFT
    send, decide = Privilege.SOURCE_DRAFT, Privilege.SOURCE_APPROVE
    can_restore = True
    area = ("mpns", "MPNs")

    def shown(self) -> QuerySet[ManufacturerPart]:
        return ManufacturerPart.objects.select_related("manufacturer")

    def about(self, subject: ManufacturerPart) -> str:
        return subject.description

    def check_discard(self, subject: ManufacturerPart) -> None:
        mpn_discarding.send(sender=ManufacturerPart, item=subject)


@dataclass(frozen=True)
class MpnDetails:
    """What people enter about an MPN."""

    manufacturer: str
    mpn: str
    description: str = ""
    datasheet_url: str = ""
    rohs: str = Rohs.UNKNOWN
    custom_made: bool = False
    notes: str = ""


def _state(item: ManufacturerPart) -> dict[str, Any]:
    return {
        "manufacturer": item.manufacturer.name,
        "mpn": item.mpn,
        "description": item.description,
        "datasheet": item.datasheet_url,
        "rohs": item.get_rohs_display(),
        "custom_made": item.custom_made,
        "notes": item.notes,
    }


def _identify(actor: User, item: ManufacturerPart, details: MpnDetails, *, confirmed: bool) -> None:
    """Set manufacturer and MPN. Unusual input needs a confirmation."""
    mpn, name = details.mpn.strip(), details.manufacturer.strip()
    key = match_key(mpn)
    if not key:
        raise Invalid(fields={"mpn": "The MPN needs letters or digits."})
    if not match_key(name):
        raise Invalid(fields={"manufacturer": "Enter the manufacturer."})
    manufacturer = find_manufacturer(name)
    doubts, similar = [], []
    if manufacturer is None:
        similar = similar_manufacturers(name)
        hint = (
            f"It looks like {', '.join(str(maker) for maker in similar)}."
            if similar
            else "Check the spelling."
        )
        doubts.append(f"“{name}” is a new manufacturer. {hint}")
    same = ManufacturerPart.objects.filter(key=key).exclude(pk=item.pk)
    for other in same.select_related("manufacturer"):
        if other.manufacturer == manufacturer and other.mpn == mpn:
            if other.state == State.DISCARDED:
                raise Conflict(f"{other} was discarded. Restore it instead.")
            raise Conflict(f"{other} already exists.")
        if other.state != State.DISCARDED:
            doubts.append(f"{other} already exists and looks similar.")
    if doubts and not confirmed:
        details_ = {"manufacturers": [{"id": str(m.pk), "name": m.name} for m in similar]}
        raise NeedsConfirmation(doubts, details_)
    item.manufacturer = manufacturer or create_manufacturer(actor, name)
    item.mpn, item.key = mpn, key


def _describe(item: ManufacturerPart, details: MpnDetails) -> None:
    item.description = details.description.strip()
    item.datasheet_url = details.datasheet_url.strip()
    item.rohs, item.custom_made = details.rohs, details.custom_made
    item.notes = details.notes.strip()


@transaction.atomic
def create_mpn(actor: User, details: MpnDetails, *, confirmed: bool = False) -> ManufacturerPart:
    require(actor, Privilege.SOURCE_DRAFT)
    item = ManufacturerPart()
    _identify(actor, item, details, confirmed=confirmed)
    _describe(item, details)
    begin(actor, item)
    record(actor, "mpn.created", item, after=_state(item))
    return item


@transaction.atomic
def update_mpn(
    actor: User,
    item: ManufacturerPart,
    version: int,
    details: MpnDetails,
    *,
    reason: str = "",
    confirmed: bool = False,
) -> ManufacturerPart:
    """Everything can be changed in a draft. After the approval, manufacturer and MPN are fixed."""
    require(actor, Privilege.SOURCE_DRAFT)
    item = lock(item)
    if item.state == State.IN_REVIEW:
        raise Conflict("This MPN is waiting for approval. Take it back to change it.")
    if item.state == State.DISCARDED:
        raise Conflict("This MPN was discarded. Restore it to change it.")
    if item.version != version:
        raise Outdated()
    before = _state(item)
    renamed = find_manufacturer(details.manufacturer) != item.manufacturer
    if renamed or details.mpn.strip() != item.mpn:
        if item.is_approved:
            raise Conflict("This MPN is approved, so its manufacturer and MPN are fixed.")
        _identify(actor, item, details, confirmed=confirmed)
    _describe(item, details)
    after = _state(item)
    if before == after:
        return item
    if item.is_approved:
        reason = need_reason(reason)
    else:
        contribute(actor, item)
    item.version += 1
    item.save_checked()
    record_change(actor, "mpn.changed", item, before, after, reason=reason.strip())
    return item


@transaction.atomic
def set_status(
    actor: User,
    item: ManufacturerPart,
    *,
    status: MpnStatus,
    source: str,
    last_buy_date: date | None = None,
) -> ManufacturerPart:
    """Record a status check. It counts at once for every part that uses the MPN."""
    require(actor, Privilege.SOURCE_DRAFT)
    item = lock(item)
    if item.state == State.DISCARDED:
        raise Conflict("This MPN was discarded. Restore it to change it.")
    if status == MpnStatus.LAST_BUY and not last_buy_date:
        raise Invalid(fields={"last_buy_date": "Enter the last order date."})
    if status != MpnStatus.LAST_BUY:
        last_buy_date = None
    entry = StatusRecord(
        manufacturer_part=item,
        status=status,
        last_buy_date=last_buy_date,
        source=source.strip(),
        by=actor,
    ).save_checked()
    before = {"status": item.get_status_display(), "last_buy_date": str(item.last_buy_date or "")}
    item.status, item.last_buy_date, item.checked_at = status, last_buy_date, entry.at
    item.save(update_fields=["status", "last_buy_date", "checked_at"])
    after = {"status": status.label, "last_buy_date": str(last_buy_date or "")}
    # Also without a change: that somebody checked is worth knowing.
    record(actor, "mpn.status", item, before=before, after=after, reason=entry.source)
    return item


def check_due(items: QuerySet[ManufacturerPart]) -> QuerySet[ManufacturerPart]:
    """MPNs in use or in preparation whose status was not checked for a year."""
    old = Q(checked_at=None) | Q(checked_at__lt=timezone.now() - CHECK_AFTER)
    return items.filter(old).exclude(status=MpnStatus.OBSOLETE).exclude(state=State.DISCARDED)


def is_check_due(item: ManufacturerPart) -> bool:
    if item.status == MpnStatus.OBSOLETE or item.state == State.DISCARDED:
        return False
    return item.checked_at is None or item.checked_at < timezone.now() - CHECK_AFTER
