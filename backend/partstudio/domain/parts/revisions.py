"""Rules for parts: their numbers, their content in revisions, and their approval."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet

from partstudio.core.errors import Conflict, Denied, Invalid, Missing, Outdated, need_reason
from partstudio.core.models import lock
from partstudio.core.text import one_line
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    Organisation,
    Part,
    PartOrigin,
    PartRevision,
)
from partstudio.domain.parts.numbering import accept_number, issue_number
from partstudio.domain.parts.parameters import (
    check_complete,
    copy_values,
    drop_other_values,
    set_values,
    shown_values,
)
from partstudio.platform.audit.log import differing, record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import OPEN, Contributor, State, Step
from partstudio.platform.reviews.steps import begin, candidates, decide_along, submit
from partstudio.platform.reviews.workflow import Evidence, Workflow, rows_about, workflow_of


@dataclass(frozen=True)
class PartContent:
    """What people enter about a part."""

    description: str
    notes: str = ""
    # By the ID of the parameter. The others stay as they are, an empty text removes a value.
    values: Mapping[UUID, str] = field(default_factory=dict)


@dataclass(frozen=True)
class PartIdentity:
    """What a part is called and where it belongs. All of it is fixed by the first approval."""

    organisation: Organisation
    category: Category
    kpn: str


def content_of(revision: PartRevision) -> dict[str, Any]:
    """For the audit log."""
    return {
        "revision": revision.number,
        "description": revision.description,
        "notes": revision.notes,
        **shown_values(revision),
    }


# --- New parts -------------------------------------------------------------


@transaction.atomic
def create_part(
    actor: User, organisation: Organisation, category: Category, content: PartContent
) -> Part:
    """Create a part with the next free number and a first draft."""
    require(actor, Privilege.PART_DRAFT)
    kpn = issue_number(organisation, category)
    identity = PartIdentity(organisation, category, kpn)
    return _create(actor, identity, PartOrigin.AUTOMATIC, content)


@transaction.atomic
def create_existing_part(actor: User, identity: PartIdentity, content: PartContent) -> Part:
    """Enter a part that already has a number."""
    require(actor, Privilege.PART_DRAFT)
    _may_enter_numbers(actor, identity.organisation)
    kpn = accept_number(identity.organisation, identity.category, identity.kpn)
    return _create(actor, replace(identity, kpn=kpn), PartOrigin.EXISTING, content)


def _may_enter_numbers(actor: User, organisation: Organisation) -> None:
    """Everybody who prepares parts, unless PartStudio normally issues the numbers."""
    if organisation.pattern:
        require(actor, Privilege.IMPORT_RUN)


def can_identify(actor: User, part: Part) -> bool:
    """Whether this person can still correct what the part is called and where it belongs."""
    allowed = not part.organisation.pattern or actor.may(Privilege.IMPORT_RUN)
    return part.can_be_corrected and allowed and actor.may(Privilege.PART_DRAFT)


def _create(actor: User, identity: PartIdentity, origin: PartOrigin, content: PartContent) -> Part:
    revision = PartRevision(
        number=1, description=content.description.strip(), notes=content.notes.strip()
    )
    # The two refer to each other. The database checks that at the end of the transaction.
    revision.part = part = Part.objects.create(
        kpn=identity.kpn,
        organisation=identity.organisation,
        category=identity.category,
        origin=origin,
        created_by=actor,
        shown=revision,
    )
    begin(actor, revision)
    set_values(revision, content.values)
    after = {"origin": origin.label, **_identity_of(part), **content_of(revision)}
    record(actor, "part.created", part, after=after)
    return part


def _identity_of(part: Part) -> dict[str, Any]:
    """For the audit log."""
    return {"organisation": part.organisation.name, "category": str(part.category)}


def _identify(actor: User, part: Part, identity: PartIdentity) -> None:
    """Correct a number, or where the part belongs. Only until it was approved once."""
    organisation, category, kpn = identity.organisation, identity.category, one_line(identity.kpn)
    if (organisation, category, kpn) == (part.organisation, part.category, part.kpn):
        return
    if not part.can_be_corrected:
        raise Conflict("The number and the category of this part are fixed.")
    _may_enter_numbers(actor, organisation)
    before = {"number": part.kpn, **_identity_of(part)}
    part.kpn = accept_number(organisation, category, kpn, of=part)
    part.organisation, part.category = organisation, category
    part.save(update_fields=["organisation", "category", "kpn"])
    after = {"number": part.kpn, **_identity_of(part)}
    record_change(actor, "part.corrected", part, before, after)


# --- Changing the content --------------------------------------------------


def open_revision(part: Part) -> PartRevision | None:
    return part.revisions.filter(state__in=OPEN).first()


def refuse_discarded(part: Part) -> None:
    """Nothing can be added to it, because nobody would send or approve that."""
    if part.is_discarded:
        raise Conflict(f"{part.kpn} was discarded. Edit the part first to use its number again.")


def editable_revision(part: Part) -> PartRevision:
    """What the edit page starts from: the draft, else the approved or the latest content."""
    return open_revision(part) or part.shown


@transaction.atomic
def change_part(
    actor: User,
    part: Part,
    source: UUID,
    version: int,
    content: PartContent,
    *,
    identity: PartIdentity | None = None,
    reason: str = "",
) -> PartRevision:
    """Save the edit page. An approved part gets its new revision only here.

    The source is the revision that the page showed: the draft, or the approved content.
    """
    require(actor, Privilege.PART_DRAFT)
    if identity:
        lock(identity.organisation)  # before the part, as when an organisation is changed
    part = lock(part)
    shown = editable_revision(part)
    if shown.pk != source:
        raise Outdated()
    if shown.is_open:
        shown = workflow_of(shown).acquire_draft(actor, shown, version)
    elif shown.version != version:
        raise Outdated()
    if identity:
        _identify(actor, part, identity)
        shown.part = part
    if shown.is_open:
        return _edit_draft(actor, shown, content, reason)
    return _start_revision(actor, part, shown, content, reason)


def _edit_draft(
    actor: User, revision: PartRevision, content: PartContent, reason: str
) -> PartRevision:
    before = {**content_of(revision), "change_reason": revision.change_reason}
    drop_other_values(revision)
    if revision.change_reason:
        revision.change_reason = need_reason(reason, "Say why the part needs a new revision.")
    revision.description = content.description.strip()
    revision.notes = content.notes.strip()
    revision.save_checked()
    set_values(revision, content.values)
    after = {**content_of(revision), "change_reason": revision.change_reason}
    record_change(actor, "part_revision.edited", revision, before, after)
    return revision


def _start_revision(
    actor: User, part: Part, source: PartRevision, content: PartContent, reason: str
) -> PartRevision:
    """Begin as a copy of the shown content, with the changes."""
    reason = need_reason(reason, "Say why the part needs a new revision.")
    revision = PartRevision(
        part=part,
        number=part.revisions.all()[0].number + 1,
        description=content.description.strip(),
        notes=content.notes.strip(),
        change_reason=reason,
    )
    begin(actor, revision)
    copy_values(source, revision)
    set_values(revision, content.values)
    before = {**content_of(source), "revision": revision.number}
    if part.current is None:  # it was discarded, so that it is back is change enough
        part.shown = revision
        part.save(update_fields=["shown"])
    elif before == content_of(revision):
        raise Invalid("Nothing was changed.")
    old, new = differing(content_of(source), content_of(revision))
    record(actor, "part_revision.started", revision, before=old, after=new, reason=reason)
    return revision


# --- Approval --------------------------------------------------------------


def new_uses(part: Part) -> QuerySet[MpnUse]:
    """Proposed MPNs of the part. They are approved together with a revision in review."""
    return part.uses.filter(state=State.IN_REVIEW).select_related(
        "part", "manufacturer_part__manufacturer"
    )


def send_if_draft(actor: User, item: ManufacturerPart, part: Part, to: User | None = None) -> None:
    """Send an MPN for its own approval, because this part waits for it."""
    if item.state != State.DRAFT:
        return
    if not actor.may(Privilege.SOURCE_DRAFT):
        raise Denied(f"{item} is a draft. Somebody who may maintain MPNs has to send it first.")
    if to and to not in candidates(workflow_of(item), item).approvers:
        to = None  # then everyone who can approve MPNs sees it
    submit(actor, item, None, to=to, text=f"Needed for {part.kpn}")


def not_approved(item: ManufacturerPart) -> str:
    """Why no part can get this MPN yet, or nothing."""
    if item.is_approved:
        return ""
    if item.state == State.DRAFT:
        return f"{item} is a draft. It has to be sent and approved first."
    return f"{item} is not approved yet. Approve the MPN itself first."


class PartWorkflow(Workflow[PartRevision]):
    model = PartRevision
    view, edit = Privilege.PART_VIEW, Privilege.PART_DRAFT
    send, decide = Privilege.PART_SUBMIT, Privilege.PART_APPROVE
    area = ("parts", "Parts")

    def shown(self) -> QuerySet[PartRevision]:
        return PartRevision.objects.select_related("part__category", "part__organisation")

    def about(self, subject: PartRevision) -> str:
        return subject.description

    def lock(self, subject: PartRevision) -> PartRevision:
        # The part is locked first everywhere, so two actions cannot block each other.
        lock(subject.part)
        return lock(subject)

    def check_ready(self, subject: PartRevision) -> None:
        check_complete(subject)

    def obstacle(self, actor: User, subject: PartRevision) -> str:
        uses = new_uses(subject.part)
        if not uses:
            return ""
        if not actor.may(Privilege.SOURCE_APPROVE):
            return "It uses new MPNs, which you may not approve."
        for use in uses:
            if reason := not_approved(use.manufacturer_part):
                return reason
        if not settings.ALLOW_SELF_APPROVAL and any(use.created_by_id == actor.pk for use in uses):
            return "You proposed one of its MPNs, so someone else must approve it."
        return ""

    def blocked(self, actor: User) -> Q:
        uses = MpnUse.objects.filter(part=OuterRef("part"), state=State.IN_REVIEW)
        if not actor.may(Privilege.SOURCE_APPROVE):
            return Q(Exists(uses))
        not_ready = ~Q(manufacturer_part__state=State.APPROVED)
        if not settings.ALLOW_SELF_APPROVAL:
            mine = rows_about(Contributor, MpnUse.AUDIT_TYPE).filter(user=actor)
            not_ready |= Q(Exists(mine))
        return Q(Exists(uses.filter(not_ready)))

    def along(self, subject: PartRevision) -> Iterable[MpnUse]:
        return new_uses(subject.part) if subject.is_open else ()

    def submitted(self, actor: User, subject: PartRevision, to: User | None) -> None:
        """Its new MPNs have to be approved first, so nobody should have to send them too."""
        for use in new_uses(subject.part):
            send_if_draft(actor, use.manufacturer_part, subject.part, to)

    def approved(self, actor: User, subject: PartRevision) -> Evidence:
        """The revision becomes the valid one, and the part may use its new MPNs."""
        part = subject.part
        before = content_of(part.current) if part.current else {}
        part.current = part.shown = subject
        part.save(update_fields=["current", "shown"])
        self._close_uses(actor, subject, Step.APPROVED, f"Together with {subject}")
        content = content_of(subject)
        old, new = differing(before, content)
        return Evidence(before=old if before else None, after=new, snapshot=content)

    def ended(self, actor: User, subject: PartRevision, text: str) -> None:
        """MPNs that were waiting for the part's first approval are given up too."""
        if subject.part.current_id is None:
            self._close_uses(actor, subject, Step.DISCARDED, text)

    def _close_uses(self, actor: User, revision: PartRevision, step: Step, text: str) -> None:
        for use in new_uses(revision.part):
            # First, because the database protects a proposal that has ended.
            use.decided_with = revision
            use.save(update_fields=["decided_with"])
            decide_along(actor, use, step, text)


# --- Do not use ------------------------------------------------------------


def _use_state(part: Part) -> dict[str, Any]:
    return {
        "do_not_use": part.do_not_use,
        "replaced_by": str(part.replaced_by or ""),
        "why": part.do_not_use_reason,
    }


def _set_use(
    actor: User,
    part: Part,
    action: str,
    *,
    do_not_use: bool,
    replaced_by: Part | None,
    reason: str,
) -> Part:
    reason = need_reason(reason, "Say why.")
    before = _use_state(part)
    part.do_not_use, part.replaced_by = do_not_use, replaced_by
    part.do_not_use_reason = reason if do_not_use else ""
    part.save_checked(exclude=("current",))
    record_change(actor, action, part, before, _use_state(part), reason=reason)
    return part


@transaction.atomic
def stop_using(actor: User, part: Part, *, reason: str, replaced_by: str = "") -> Part:
    """Warn against a part, and name the KPN to use instead if there is one."""
    require(actor, Privilege.PART_DRAFT)
    kpn = replaced_by.strip()
    # Both are locked, so two parts cannot replace each other.
    both = Part.objects.select_for_update().filter(Q(pk=part.pk) | Q(kpn=kpn)).order_by("pk")
    found = {item.kpn: item for item in both}
    if part.kpn not in found:
        raise Missing("This part does not exist.")
    other = found.get(kpn)
    if kpn:
        problem = ""
        if other is None:
            problem = f"There is no part {kpn}."
        elif other.pk == part.pk:
            problem = "A part cannot replace itself."
        elif other.do_not_use:
            problem = f"{kpn} is itself marked as do not use."
        elif other.current_id is None:
            problem = f"{kpn} is not approved yet."
        if problem:
            raise Invalid(fields={"replaced_by": problem})
    return _set_use(
        actor,
        found[part.kpn],
        "part.do_not_use",
        do_not_use=True,
        replaced_by=other,
        reason=reason,
    )


@transaction.atomic
def use_again(actor: User, part: Part, *, reason: str) -> Part:
    require(actor, Privilege.PART_DRAFT)
    part = lock(part)
    return _set_use(
        actor, part, "part.use_again", do_not_use=False, replaced_by=None, reason=reason
    )
