"""The MPNs that a part may use, and what a reviewer sees of a part's revision."""

from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from ninja import Router
from pydantic import BaseModel

from partstudio.core.errors import Conflict, Invalid
from partstudio.core.models import get
from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts import avl
from partstudio.domain.parts.comparison import compare_part
from partstudio.domain.parts.models import MpnUse, PartRevision
from partstudio.domain.parts.queries import suggest_mpns
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import (
    MpnInfo,
    MpnRef,
    PersonRef,
    mpn_info,
    mpn_ref,
    person,
    person_or_none,
)
from partstudio.interfaces.api.parts import find_part
from partstudio.interfaces.api.reviews import ReviewAction, ReviewRef, review_ref
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.workflow import workflow_of

router = Router(tags=["Parts"])


class UsedMpn(BaseModel):
    """An MPN that a part may use, or that was proposed for it."""

    id: UUID  # of the use, not of the MPN
    version: int
    mpn: MpnInfo
    restriction: str
    state: State
    proposed_at: datetime
    proposed_by: PersonRef
    decided_at: datetime | None
    decided_by: PersonRef | None
    review: ReviewRef | None  # where it is decided, while it waits
    removal: ReviewAction | None  # the step that removes it, if this person may


def _removal(user: User, use: MpnUse) -> ReviewAction | None:
    if use.state == State.IN_REVIEW and user.may(Privilege.SOURCE_DRAFT):
        return ReviewAction.TAKE_BACK
    if use.state == State.APPROVED and user.may(Privilege.SOURCE_APPROVE):
        return ReviewAction.REVOKE
    return None


def used_mpns(user: User, uses: Iterable[MpnUse]) -> list[UsedMpn]:
    return [
        UsedMpn(
            id=use.pk,
            version=use.version,
            mpn=mpn_info(use.manufacturer_part),
            restriction=use.restriction,
            state=State(use.state),
            proposed_at=use.created_at,
            proposed_by=person(use.created_by),
            decided_at=use.decided_at,
            decided_by=person_or_none(use.decided_by),
            review=review_ref(workflow_of(use).belongs_to(use) or use)
            if use.state == State.IN_REVIEW
            else None,
            removal=_removal(user, use),
        )
        for use in uses
    ]


def _listed(user: User, kpn: str) -> list[UsedMpn]:
    return used_mpns(user, avl.listed_uses(find_part(kpn)))


@router.get("/parts/{number:kpn}/mpns", response=list[UsedMpn])
def list_part_mpns(request: Request, kpn: str) -> list[UsedMpn]:
    require(request.user, Privilege.PART_VIEW)
    return _listed(request.user, kpn)


class MpnSuggestions(BaseModel):
    items: list[MpnInfo]
    known: MpnRef | None  # exactly this MPN, if it was discarded or is listed already
    known_state: State | None


@router.get("/parts/{number:kpn}/mpn-suggestions", response=MpnSuggestions)
def suggest_part_mpns(request: Request, kpn: str, q: str = "") -> MpnSuggestions:
    """MPNs that are not listed for the part yet, also those that are not approved."""
    require(request.user, Privilege.SOURCE_DRAFT)
    items = [mpn_info(item) for item in suggest_mpns(find_part(kpn), q)]
    known = None
    if not items and (key := match_key(q)):
        same = ManufacturerPart.objects.filter(key=key).select_related("manufacturer")
        known = same.first()
    return MpnSuggestions(
        items=items,
        known=mpn_ref(known) if known else None,
        known_state=State(known.state) if known else None,
    )


class NewPartMpn(BaseModel):
    mpn_id: UUID | None = None
    mpn: str = ""  # if no suggestion was chosen
    restriction: str = ""
    reason: str = ""


def _chosen(data: NewPartMpn) -> ManufacturerPart:
    items = ManufacturerPart.objects.select_related("manufacturer")
    if data.mpn_id:
        return get(items, pk=data.mpn_id)
    text = data.mpn.strip()
    if not match_key(text):
        raise Invalid(fields={"mpn": "Enter an MPN."})
    found = list(items.filter(key=match_key(text)))
    found = [item for item in found if item.state != State.DISCARDED] or found
    exact = [item for item in found if item.mpn == text]
    found = exact if len(exact) == 1 else found
    if not found:
        raise Invalid(fields={"mpn": f"{text} does not exist yet. Create the MPN first."})
    if len(found) > 1:
        raise Conflict("Several MPNs match. Choose the right one from the suggestions.")
    return found[0]


@router.post("/parts/{number:kpn}/mpns", response={201: list[UsedMpn]})
def propose_part_mpn(request: Request, kpn: str, data: NewPartMpn) -> list[UsedMpn]:
    """Ask to use an MPN for the part. Somebody else approves it, after the MPN itself."""
    require(request.user, Privilege.SOURCE_DRAFT)
    avl.propose_mpn(
        request.user,
        find_part(kpn),
        _chosen(data),
        restriction=data.restriction,
        reason=data.reason,
    )
    return _listed(request.user, kpn)


# --- What a reviewer sees --------------------------------------------------


class ValueChange(BaseModel):
    name: str
    before: str
    after: str
    changed: bool


class PartRevisionDetail(BaseModel):
    """The whole content of one revision, beside the approved one if there is one."""

    id: UUID
    kpn: str
    number_is_final: bool  # otherwise the approval of this revision makes it final
    number: int
    state: State
    change_reason: str
    compared_with: int | None  # the number of the approved revision before this one
    changes: list[ValueChange]  # also what stays the same
    new_mpns: list[UsedMpn]  # decided together with this revision
    mpns_in_use: list[UsedMpn]  # they stay approved


@router.get("/part-revisions/{uuid:revision_id}", response=PartRevisionDetail)
def get_part_revision(request: Request, revision_id: UUID) -> PartRevisionDetail:
    require(request.user, Privilege.PART_VIEW)
    parts = PartRevision.objects.select_related("part__category", "part__organisation")
    revision = get(parts, pk=revision_id)
    comparison = compare_part(revision)
    new = avl.uses_decided_with(revision)
    in_use = MpnUse.objects.none()
    if revision.is_open:  # afterwards it would show the MPNs of today
        in_use = avl.listed_uses(revision.part).filter(state=State.APPROVED)
    return PartRevisionDetail(
        id=revision.pk,
        kpn=revision.part.kpn,
        number_is_final=not revision.part.can_be_corrected,
        number=revision.number,
        state=State(revision.state),
        change_reason=revision.change_reason,
        compared_with=comparison.base.number if comparison.base else None,
        changes=[
            ValueChange(
                name=field.name, before=field.before, after=field.after, changed=field.changed
            )
            for field in comparison.fields
        ],
        new_mpns=used_mpns(request.user, new),
        mpns_in_use=used_mpns(request.user, in_use),
    )


class MpnUseDetail(BaseModel):
    """A proposal that is decided on its own."""

    use: UsedMpn
    kpn: str
    description: str
    others: list[UsedMpn]  # that the part may use already


@router.get("/mpn-uses/{uuid:use_id}", response=MpnUseDetail)
def get_mpn_use(request: Request, use_id: UUID) -> MpnUseDetail:
    require(request.user, Privilege.PART_VIEW)
    uses = MpnUse.objects.select_related(
        "part__shown", "manufacturer_part__manufacturer", "created_by", "decided_by"
    )
    use = get(uses, pk=use_id)
    others = uses.filter(part=use.part, state=State.APPROVED).exclude(pk=use.pk)
    return MpnUseDetail(
        use=used_mpns(request.user, [use])[0],
        kpn=use.part.kpn,
        description=use.part.shown.description,
        others=used_mpns(request.user, others),
    )
