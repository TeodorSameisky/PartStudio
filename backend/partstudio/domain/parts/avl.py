"""Rules for the MPNs that a part may use, its approved vendor list (AVL)."""

from collections.abc import Iterable
from uuid import UUID

from django.db import transaction
from django.db.models import F, Q, QuerySet

from partstudio.core.errors import Conflict
from partstudio.core.models import lock
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import MpnUse, Part, PartRevision
from partstudio.domain.parts.revisions import new_uses
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import OPEN, State, Step
from partstudio.platform.reviews.steps import begin
from partstudio.platform.reviews.workflow import Workflow

LISTED = (State.IN_REVIEW, State.APPROVED)
SHOWN = ("part", "manufacturer_part__manufacturer", "created_by", "decided_by")


class MpnUseWorkflow(Workflow[MpnUse]):
    """There is no draft: a proposal waits for its decision at once."""

    model = MpnUse
    view, edit = Privilege.PART_VIEW, Privilege.SOURCE_DRAFT
    send, decide = Privilege.SOURCE_DRAFT, Privilege.SOURCE_APPROVE
    taken_back_to, returned_to = State.DISCARDED, State.REJECTED
    can_discard, can_revoke = False, True
    area = ("parts", "Parts")
    words = {
        Step.SUBMITTED: "MPN proposed for a part",
        Step.TAKEN_BACK: "MPN proposal withdrawn",
        Step.DISCARDED: "MPN proposal withdrawn",
        Step.APPROVED: "MPN approved for a part",
        Step.REJECTED: "MPN rejected for a part",
        Step.REVOKED: "MPN removed from a part",
    }

    def shown(self) -> QuerySet[MpnUse]:
        return MpnUse.objects.select_related("part", "manufacturer_part__manufacturer")

    def about(self, subject: MpnUse) -> str:
        return subject.restriction or subject.manufacturer_part.description

    def lock(self, subject: MpnUse) -> MpnUse:
        lock(subject.part)
        return lock(subject)

    def belongs_to(self, subject: MpnUse) -> PartRevision | None:
        """The part revision whose approval includes this MPN, if there is one.

        A part that was never approved takes its MPNs along from the first draft. Otherwise an
        MPN is decided on its own, unless a revision is in review at the same time.
        """
        if subject.state != State.IN_REVIEW:
            return None
        revision = subject.part.revisions.filter(state__in=OPEN).first()
        if revision and (revision.state == State.IN_REVIEW or not subject.part.current_id):
            return revision
        return None

    def on_their_own(self, records: QuerySet[MpnUse]) -> QuerySet[MpnUse]:
        first = Q(part__current=None, part__revisions__state=State.DRAFT)
        together = Q(part__revisions__state=State.IN_REVIEW) | first
        with_a_part = MpnUse.objects.filter(together, state=State.IN_REVIEW)
        return records.exclude(pk__in=with_a_part.values("pk"))

    def obstacle(self, actor: User, subject: MpnUse) -> str:
        if not subject.manufacturer_part.is_approved:
            return "This MPN is not approved yet. Approve the MPN itself first."
        return ""

    def decidable_by(self, actor: User, records: QuerySet[MpnUse]) -> QuerySet[MpnUse]:
        return records.filter(manufacturer_part__state=State.APPROVED)

    def ended(self, actor: User, subject: MpnUse, text: str) -> None:
        _look_again(subject.part)


def _look_again(part: Part) -> None:
    """The reviewer of a revision must notice that the part's list of MPNs has changed."""
    waiting = part.revisions.filter(state=State.IN_REVIEW)
    waiting.update(version=F("version") + 1)


@transaction.atomic
def propose_mpn(
    actor: User, part: Part, item: ManufacturerPart, *, restriction: str = "", reason: str = ""
) -> MpnUse:
    """Ask to use an approved MPN for a part."""
    require(actor, Privilege.SOURCE_DRAFT)
    part, item = lock(part), lock(item)
    if not item.is_approved:
        raise Conflict(f"{item} is not approved yet. Approve the MPN itself first.")
    if part.uses.filter(manufacturer_part=item, state__in=LISTED).exists():
        raise Conflict(f"{item} is already listed for {part.kpn}.")
    use = MpnUse(part=part, manufacturer_part=item, restriction=restriction.strip())
    begin(actor, use, in_review=True, text=reason)
    _look_again(part)
    return use


def listed_uses(part: Part) -> QuerySet[MpnUse]:
    """The MPNs the part may use, and the proposed ones."""
    return part.uses.filter(state__in=LISTED).select_related(*SHOWN)


def uses_decided_with(revision: PartRevision) -> list[MpnUse]:
    """The MPNs that are, or were, approved together with this revision."""
    if revision.is_open:
        flow = MpnUseWorkflow()
        waiting = new_uses(revision.part).select_related(*SHOWN)
        return [use for use in waiting if flow.belongs_to(use)]
    return list(revision.uses.select_related(*SHOWN))


def approved_mpns(part_ids: Iterable[UUID]) -> dict[UUID, list[ManufacturerPart]]:
    """The MPNs that each of these parts may use, in alphabetical order."""
    return _mpns(part_ids, State.APPROVED)


def proposed_mpns(part_ids: Iterable[UUID]) -> dict[UUID, list[ManufacturerPart]]:
    return _mpns(part_ids, State.IN_REVIEW)


def _mpns(part_ids: Iterable[UUID], state: State) -> dict[UUID, list[ManufacturerPart]]:
    uses = MpnUse.objects.filter(part__in=list(part_ids), state=state)
    found: dict[UUID, list[ManufacturerPart]] = {}
    for use in uses.select_related("manufacturer_part__manufacturer"):
        found.setdefault(use.part_id, []).append(use.manufacturer_part)
    return found
