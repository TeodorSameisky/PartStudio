"""Rules for manufacturers, MPNs, their status and their approval for a KPN."""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Case, Count, F, Q, When
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from parts.models import Part, PartRevision
from parts.services import Outdated, new_mpns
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
from sources.names import looks_alike, maker_key

State = ApprovedSource.State
Approval = ManufacturerPart.State
CHECK_AFTER = timedelta(days=365)


class NeedsConfirmation(ValidationError):
    """Probably a mistake, but the user may insist. `similar` are manufacturers to use instead."""

    similar = ()


def _need_reason(reason):
    if not reason.strip():
        raise ValidationError("Say why you change this.")


# --- Manufacturers ---------------------------------------------------------


def find_manufacturer(name):
    found = ManufacturerName.objects.filter(key=maker_key(name)).select_related("manufacturer")
    return found[0].manufacturer if found else None


def similar_manufacturers(name, *, besides=None):
    """Manufacturers that probably are the same company, for a person to decide."""
    names = ManufacturerName.objects.select_related("manufacturer")
    if besides:
        names = names.exclude(manufacturer=besides)
    found = {n.manufacturer.pk: n.manufacturer for n in names if looks_alike(n.name, name)}
    return sorted(found.values(), key=lambda maker: maker.name.casefold())


def _add_name(manufacturer, name):
    key = maker_key(name)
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
def update_manufacturer(actor, manufacturer, *, name, reason, other_name="", remove=None):
    """Rename it, or add or remove a spelling. Earlier names keep working."""
    require(actor, Privilege.SOURCE_DRAFT)
    _need_reason(reason)
    manufacturer = Manufacturer.objects.select_for_update().get(pk=manufacturer.pk)
    before = _names(manufacturer)
    manufacturer.name = name
    _add_name(manufacturer, name)
    if other_name:
        _add_name(manufacturer, other_name)
    if remove:
        spelling = manufacturer.names.filter(pk=remove).first()
        if spelling and spelling.key == maker_key(name):
            raise ValidationError("The name of the manufacturer cannot be removed.")
        if spelling:
            spelling.delete()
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


@transaction.atomic
def merge_manufacturers(actor, manufacturer, other, *, reason):
    """Move all MPNs and spellings of `other` to this manufacturer. `other` disappears."""
    require(actor, Privilege.SOURCE_APPROVE)  # approved MPNs change their manufacturer
    _need_reason(reason)
    if manufacturer.pk == other.pk:
        raise ValidationError("Choose another manufacturer.")
    locked = Manufacturer.objects.select_for_update().order_by("pk")
    both = locked.in_bulk([manufacturer.pk, other.pk])
    if len(both) != 2:
        raise ValidationError("One of the manufacturers no longer exists.")
    manufacturer, other = both[manufacturer.pk], both[other.pk]
    ours = set(manufacturer.parts.values_list("key", flat=True))
    twice = sorted(mpn for mpn, key in other.parts.values_list("mpn", "key") if key in ours)
    if twice:
        raise ValidationError(f"Both have the MPN {', '.join(twice[:5])}. Correct that first.")
    before = _names(manufacturer)
    moved = list(other.parts.values_list("mpn", flat=True))
    ManufacturerPart.objects.filter(manufacturer=other).update(manufacturer=manufacturer)
    other.names.update(manufacturer=manufacturer)
    name = other.name
    other.delete()
    # A name that was stored before company forms were ignored gets its new key now.
    for entry in manufacturer.names.all():
        key = maker_key(entry.name)
        if entry.key != key and not ManufacturerName.objects.filter(key=key).exists():
            entry.key = key
            entry.save(update_fields=["key"])
    record(
        actor,
        "manufacturer.merged",
        manufacturer,
        before={**before, "merged": ""},
        after={**_names(manufacturer), "merged": f"{name}: {', '.join(moved) or 'no MPNs'}"},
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
        "custom_made": "Yes" if item.custom_made else "No",
        "notes": item.notes,
    }


def _identify(actor, item, manufacturer_name, mpn, confirmed):
    """Set manufacturer and MPN. Unusual input needs a confirmation."""
    mpn = mpn.strip()
    key = match_key(mpn)
    if not key:
        raise ValidationError("The MPN needs letters or digits.")
    manufacturer = find_manufacturer(manufacturer_name)
    doubts, similar = [], []
    if manufacturer is None:
        similar = similar_manufacturers(manufacturer_name)
        hint = (
            f"It looks like {', '.join(str(maker) for maker in similar)}."
            if similar
            else "Check the spelling."
        )
        doubts.append(f"“{manufacturer_name}” is a new manufacturer. {hint}")
    same = ManufacturerPart.objects.filter(key=key).exclude(pk=item.pk)
    for other in same.select_related("manufacturer"):
        if other.manufacturer == manufacturer and other.mpn == mpn:
            if other.state == Approval.DISCARDED:
                raise ValidationError(
                    f"{other} was discarded. Restore it instead: MPNs, status “Discarded”."
                )
            raise ValidationError(f"{other} already exists.")
        if other.state != Approval.DISCARDED:
            doubts.append(f"{other} already exists and looks similar.")
    if doubts and not confirmed:
        error = NeedsConfirmation(doubts)
        error.similar = similar
        raise error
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
    custom_made=False,
    notes="",
    confirmed=False,
):
    require(actor, Privilege.SOURCE_DRAFT)
    item = ManufacturerPart(
        description=description,
        datasheet_url=datasheet_url,
        rohs=rohs,
        custom_made=custom_made,
        notes=notes,
        created_by=actor,
    )
    _identify(actor, item, manufacturer, mpn, confirmed)
    item.full_clean()
    item.save()
    item.editors.add(actor)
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
    reason="",
    rohs=None,
    custom_made=None,
    confirmed=False,
):
    require(actor, Privilege.SOURCE_DRAFT)
    item = _lock_mpn(item)
    if item.version != version:
        raise Outdated()
    if item.state == Approval.WAITING:
        raise ValidationError("This MPN is waiting for approval. Take it back to change it.")
    _need_kept(item)
    before = _details(item)
    if find_manufacturer(manufacturer) != item.manufacturer or mpn.strip() != item.mpn:
        if item.state == Approval.APPROVED or item.uses.exists():
            raise ValidationError("This MPN is approved, so its manufacturer and MPN are fixed.")
        _identify(actor, item, manufacturer, mpn, confirmed)
    item.description, item.datasheet_url, item.notes = description, datasheet_url, notes
    item.rohs = rohs or item.rohs
    item.custom_made = item.custom_made if custom_made is None else custom_made
    after = _details(item)
    if before != after:
        _need_reason(reason)
        item.version += 1
        item.full_clean()
        item.save()
        if item.state == Approval.DRAFT:
            item.editors.add(actor)
        record(actor, "mpn.changed", item, before=before, after=after, reason=reason)
    return item


def _move(actor, item, version, before, after, action, reason=""):
    item = _lock_mpn(item)
    if (item.state, item.version) != (before, version):
        raise Outdated()
    item.state = after
    item.version += 1
    if after == Approval.WAITING:
        item.submitted_at = timezone.now()
    if after == Approval.APPROVED:
        item.decided_by, item.decided_at = actor, timezone.now()
    item.save()
    record(actor, action, item, reason=reason)
    return item


@transaction.atomic
def submit_mpn(actor, item, version):
    require(actor, Privilege.SOURCE_DRAFT)
    return _move(actor, item, version, Approval.DRAFT, Approval.WAITING, "mpn.submitted")


@transaction.atomic
def take_back_mpn(actor, item, version):
    require(actor, Privilege.SOURCE_DRAFT)
    return _move(actor, item, version, Approval.WAITING, Approval.DRAFT, "mpn.taken_back")


def _need_kept(item):
    if item.state == Approval.DISCARDED:
        raise ValidationError("This MPN was discarded. Restore it to change it.")


@transaction.atomic
def discard_mpn(actor, item, version, *, note):
    """Put away an MPN that was never approved. It can be restored."""
    require(actor, Privilege.SOURCE_DRAFT)
    _need_reason(note)
    item = _lock_mpn(item)
    if item.state not in (Approval.DRAFT, Approval.WAITING):
        raise Outdated()
    if item.uses.filter(state__in=ApprovedSource.OPEN).exists():
        raise ValidationError("A part lists this MPN. Remove it there first.")
    return _move(actor, item, version, item.state, Approval.DISCARDED, "mpn.discarded", note)


@transaction.atomic
def restore_mpn(actor, item, version):
    require(actor, Privilege.SOURCE_DRAFT)
    return _move(actor, item, version, Approval.DISCARDED, Approval.DRAFT, "mpn.restored")


def may_decide_mpn(actor, item):
    if Privilege.SOURCE_APPROVE not in actor.privileges:
        return False
    return settings.ALLOW_SELF_APPROVAL or not item.editors.filter(pk=actor.pk).exists()


def _decide_mpn(actor, item, *move):
    require(actor, Privilege.SOURCE_APPROVE)
    if not may_decide_mpn(actor, item):
        raise PermissionDenied("You worked on this MPN. Someone else must decide.")
    return _move(actor, item, *move)


@transaction.atomic
def approve_mpn(actor, item, version, *, note=""):
    """The MPN itself. Its use in a part is approved with that part."""
    states = Approval.WAITING, Approval.APPROVED
    return _decide_mpn(actor, item, version, *states, "mpn.approved", note)


@transaction.atomic
def return_mpn(actor, item, version, *, note):
    if not note.strip():
        raise ValidationError("Say what needs to change.")
    states = Approval.WAITING, Approval.DRAFT
    return _decide_mpn(actor, item, version, *states, "mpn.returned", note)


def _lock_mpn(item):
    return ManufacturerPart.objects.select_for_update().get(pk=item.pk)


@transaction.atomic
def set_status(actor, item, *, status, source, last_buy_date=None):
    """Record a status check. It counts at once for every KPN using the MPN."""
    require(actor, Privilege.SOURCE_DRAFT)
    item = _lock_mpn(item)
    _need_kept(item)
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
    return items.filter(old).exclude(status=Status.OBSOLETE).exclude(state=Approval.DISCARDED)


# --- Approval for a KPN ----------------------------------------------------


@transaction.atomic
def propose_source(actor, part, item, *, restriction="", reason=""):
    require(actor, Privilege.SOURCE_DRAFT)
    part, waiting = _lock_part(part.pk)
    item = _lock_mpn(item)
    if item.state != Approval.APPROVED:
        raise ValidationError(f"{item} is not approved yet. Approve the MPN itself first.")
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
    waiting.update(version=F("version") + 1)
    return link


def decided_with(link):
    """The part revision whose approval includes this MPN, if there is one.

    A part that was never approved takes its MPNs along from the first draft. Otherwise
    an MPN is decided on its own, unless a revision is in review at the same time.
    """
    if link.state != State.PROPOSED:
        return None
    revision = link.part.revisions.filter(state__in=PartRevision.OPEN).first()
    if revision and (revision.state == PartRevision.State.IN_REVIEW or not link.part.current_id):
        return revision
    return None


def all_decided_with_a_part():
    first = Q(part__current=None, part__revisions__state=PartRevision.State.DRAFT)
    together = Q(part__revisions__state=PartRevision.State.IN_REVIEW) | first
    return ApprovedSource.objects.filter(together, state=State.PROPOSED).values("pk")


def may_decide(actor, link):
    if Privilege.SOURCE_APPROVE not in actor.privileges:
        return False
    return settings.ALLOW_SELF_APPROVAL or link.proposed_by_id != actor.pk


def _lock_part(part_id):
    """Always before the MPNs. A changed list needs a new look at a revision in review."""
    part = Part.objects.select_for_update().get(pk=part_id)
    waiting = part.revisions.filter(state=PartRevision.State.IN_REVIEW)
    return part, waiting


def _close(actor, link, expected, state, note, action=None):
    link = (
        ApprovedSource.objects.select_for_update(of=["self"])
        .select_related("part", "manufacturer_part__manufacturer")
        .get(pk=link.pk)
    )
    if link.state != expected:
        raise Outdated()
    link.state, link.decision_note = state, note.strip()
    link.decided_by, link.decided_at = actor, timezone.now()
    link.full_clean()
    link.save()
    record(actor, action or f"source.{state}", link, reason=link.decision_note)
    return link


def _decide(actor, link, state, note):
    require(actor, Privilege.SOURCE_APPROVE)
    _lock_part(link.part_id)
    link = ApprovedSource.objects.select_related("part", "manufacturer_part").get(pk=link.pk)
    if revision := decided_with(link):
        raise ValidationError(f"This MPN is decided together with {revision}.")
    if link.state == State.PROPOSED and not may_decide(actor, link):
        raise PermissionDenied("You proposed this. Someone else must decide.")
    if state == State.APPROVED and link.manufacturer_part.state != Approval.APPROVED:
        raise ValidationError("This MPN is not approved yet. Approve the MPN itself first.")
    return _close(actor, link, State.PROPOSED, state, note)


@transaction.atomic
def withdraw_source(actor, link, *, note=""):
    """Take back a proposal, for example when a reviewer asks for another MPN."""
    require(actor, Privilege.SOURCE_DRAFT)
    _, waiting = _lock_part(link.part_id)
    link = _close(actor, link, State.PROPOSED, State.REMOVED, note, "source.withdrawn")
    waiting.update(version=F("version") + 1)
    return link


def _together(revision):
    return f"Together with revision {revision.revision}"


def approve_with(actor, revision):
    """Called when the revision is approved, which checks the rights."""
    for link in new_mpns(revision.part):
        _close(actor, link, State.PROPOSED, State.APPROVED, _together(revision))


def mpns_of(revision):
    """MPNs that are, or were, approved together with this revision."""
    links = revision.part.sources.select_related("part", "manufacturer_part__manufacturer")
    if revision.is_open:
        return [link for link in links.filter(state=State.PROPOSED) if decided_with(link)]
    return list(links.exclude(state=State.REJECTED).filter(decision_note=_together(revision)))


def withdraw_with(actor, revision, note):
    for link in new_mpns(revision.part):
        _close(actor, link, State.PROPOSED, State.REMOVED, note[:300], "source.withdrawn")


@transaction.atomic
def approve_source(actor, link, *, note=""):
    return _decide(actor, link, State.APPROVED, note)


@transaction.atomic
def reject_source(actor, link, *, note):
    require(actor, Privilege.SOURCE_APPROVE)
    if not note.strip():
        raise ValidationError("Say why it is rejected.")
    return _decide(actor, link, State.REJECTED, note)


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
    """Approved MPNs not listed for the part. Every word must match MPN, maker or description."""
    words = text.split()[:8]
    if not any(match_key(word) for word in words):
        return ManufacturerPart.objects.none()
    listed = part.sources.filter(state__in=ApprovedSource.OPEN).values("manufacturer_part")
    found = ManufacturerPart.objects.filter(state=Approval.APPROVED).exclude(pk__in=listed)
    for word in words:
        wanted = Q(description__icontains=word)
        if key := match_key(word):
            makers = ManufacturerName.objects.filter(key__contains=maker_key(word)).values(
                "manufacturer"
            )
            wanted |= Q(key__contains=key) | Q(manufacturer__in=makers)
        found = found.filter(wanted)
    first = Case(When(key__startswith=match_key(text), then=0), default=1)
    found = found.select_related("manufacturer").order_by(first, "mpn", "manufacturer__name")
    return found[:SUGGESTIONS]
