"""Parts: finding them, their content in revisions, and where they are used."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from ninja import Query, Router
from pydantic import BaseModel, Field

from partstudio.core.errors import Invalid
from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.cad.queries import events_of_part as cad_events_of_part
from partstudio.domain.parts import revisions
from partstudio.domain.parts.models import (
    Category,
    Organisation,
    Part,
    PartOrigin,
    PartRevision,
)
from partstudio.domain.parts.parameters import ValueRow, value_rows
from partstudio.domain.parts.queries import (
    PartStatus,
    events_of_part,
    find_parts,
    open_states,
    values_for,
)
from partstudio.domain.products.usage import InProduct, where_used
from partstudio.interfaces.api.audit import AuditEntry, history
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.categories import ParameterInfo, parameter_info
from partstudio.interfaces.api.common import (
    PcbRevisionRef,
    PersonRef,
    ProductRef,
    Reason,
    person,
    person_or_none,
    product_ref,
    revision_ref,
)
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.interfaces.api.reviews import Move, SendForApproval, move, send_if_wanted
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import comment_counts, last_move, pending
from partstudio.platform.reviews.models import State, Step

router = Router(tags=["Parts"])


# --- List ------------------------------------------------------------------


class PartRow(BaseModel):
    kpn: str
    description: str
    organisation: NamedRef
    category: str  # its code
    approved: bool
    discarded: bool  # before its first approval
    open_state: State | None  # there is a draft, or a revision in review
    do_not_use: bool
    replaced_by: str | None
    values: dict[str, str]  # by the ID of the parameter


def organisation_ref(organisation: Organisation) -> NamedRef:
    return NamedRef(id=organisation.pk, name=organisation.name)


def part_rows(parts: Sequence[Part]) -> list[PartRow]:
    states, values = open_states(parts), values_for(parts)
    return [
        PartRow(
            kpn=part.kpn,
            description=part.shown.description,
            organisation=organisation_ref(part.organisation),
            category=part.category.code,
            approved=part.current_id is not None,
            discarded=part.is_discarded,
            open_state=State(states[part.pk]) if part.pk in states else None,
            do_not_use=part.do_not_use,
            replaced_by=part.replaced_by.kpn if part.replaced_by else None,
            values={str(key): text for key, text in values[part.pk].items()},
        )
        for part in parts
    ]


class PartQuery(PageQuery):
    q: str = ""  # words from the number, the description or an MPN
    organisation: UUID | None = None
    category: str = ""  # its code
    status: PartStatus | None = None
    value: list[str] = Field(default_factory=list)  # <parameter ID>:<condition>, such as 1k..10k
    sort: str = ""  # kpn, description or the ID of a parameter; a minus turns the order round
    usable: bool = False  # without parts that are marked “do not use”, and without discarded ones


def _conditions(texts: Sequence[str]) -> dict[UUID, str]:
    found = {}
    for text in texts:
        key, _, condition = text.partition(":")
        try:
            found[UUID(key)] = condition
        except ValueError:
            message = "Write a condition as <parameter ID>:<value>."
            raise Invalid(fields={"value": message}) from None
    if len(found) < len(texts):
        message = "Use one condition for each parameter. A range is written as 1k..10k."
        raise Invalid(fields={"value": message})
    return found


@router.get("/parts", response=Page[PartRow])
def list_parts(request: Request, query: Query[PartQuery]) -> Page[PartRow]:
    require(request.user, Privilege.PART_VIEW)
    category = get(Category, code=query.category) if query.category else None
    conditions = _conditions(query.value)
    if conditions and category is None:
        raise Invalid(fields={"value": "Choose a category first. The values belong to it."})
    found = find_parts(
        query=query.q.strip(),
        status=query.status or "",
        category=category,
        organisation=get(Organisation, pk=query.organisation) if query.organisation else None,
        values=conditions,
        sort=query.sort,
        usable=query.usable,
    )
    return page_of_rows(found, query, part_rows)


# --- One part --------------------------------------------------------------


class PartValue(BaseModel):
    parameter: UUID
    name: str
    value: str  # readable, empty if it is not set


class OpenRevision(BaseModel):
    """A change that is not approved yet."""

    id: UUID
    number: int
    state: State
    change_reason: str
    pending: list[PersonRef]  # who was asked and has not answered
    move: Move | None


class PartDetail(BaseModel):
    kpn: str
    number_is_final: bool  # and with it the address of the part's page
    organisation: NamedRef
    category: str
    category_name: str
    origin: PartOrigin
    # The approved content, or the latest one if nothing is approved.
    revision_id: UUID
    revision: int
    approved: bool
    discarded: bool  # before its first approval
    decided_at: datetime | None  # when it was approved or discarded, by whom, and why
    decided_by: PersonRef | None
    decision_note: str
    description: str
    notes: str
    values: list[PartValue]
    open_revision: OpenRevision | None
    do_not_use: bool
    do_not_use_reason: str
    replaced_by: str | None
    replaces: list[str]
    can_edit: bool
    can_propose: bool  # MPNs


def part_values(rows: Sequence[ValueRow]) -> list[PartValue]:
    return [
        PartValue(parameter=row.parameter.pk, name=row.parameter.name, value=row.shown)
        for row in rows
    ]


def find_part(kpn: str) -> Part:
    """The part with this number, also if someone typed it with other capital letters."""
    parts = Part.objects.select_related(
        "category", "organisation", "shown__decided_by", "replaced_by"
    )
    return get(parts, kpn__iexact=kpn)


def _open(part: Part) -> OpenRevision | None:
    revision = revisions.open_revision(part)
    if revision is None:
        return None
    return OpenRevision(
        id=revision.pk,
        number=revision.number,
        state=State(revision.state),
        change_reason=revision.change_reason,
        pending=[person(user) for user in pending(revision)],
        move=move(last_move(revision)),
    )


def part_detail(user: User, kpn: str) -> PartDetail:
    part = find_part(kpn)
    shown, opened = part.shown, _open(part)
    return PartDetail(
        kpn=part.kpn,
        number_is_final=not part.can_be_corrected,
        organisation=organisation_ref(part.organisation),
        category=part.category.code,
        category_name=part.category.name,
        origin=PartOrigin(part.origin),
        revision_id=shown.pk,
        revision=shown.number,
        approved=part.current_id is not None,
        discarded=part.is_discarded,
        decided_at=shown.decided_at,
        decided_by=person_or_none(shown.decided_by),
        decision_note=shown.decision_note,
        description=shown.description,
        notes=shown.notes,
        values=part_values(value_rows(shown)),
        open_revision=opened,
        do_not_use=part.do_not_use,
        do_not_use_reason=part.do_not_use_reason,
        replaced_by=part.replaced_by.kpn if part.replaced_by else None,
        replaces=list(part.replaces.order_by("kpn").values_list("kpn", flat=True)),
        can_edit=user.may(Privilege.PART_DRAFT)
        and not (opened and opened.state == State.IN_REVIEW),
        can_propose=user.may(Privilege.SOURCE_DRAFT) and not part.is_discarded,
    )


@router.get("/parts/{number:kpn}", response=PartDetail)
def get_part(request: Request, kpn: str) -> PartDetail:
    require(request.user, Privilege.PART_VIEW)
    return part_detail(request.user, kpn)


# --- Creating and changing -------------------------------------------------


class PartContentData(BaseModel):
    description: str
    notes: str = ""
    # By the ID of the parameter. The others stay as they are, an empty text removes a value.
    values: dict[UUID, str] = Field(default_factory=dict)


def _content(data: PartContentData) -> revisions.PartContent:
    return revisions.PartContent(data.description, data.notes, data.values)


class NewPart(PartContentData):
    organisation: UUID | None = None  # needed if there is more than one
    category: str
    kpn: str = ""  # only for a part that already has a number
    send: SendForApproval | None = None


def _organisation(pk: UUID | None) -> Organisation:
    if pk:
        return get(Organisation, pk=pk)
    first, *others = Organisation.objects.all()[:2]
    if others:
        raise Invalid(fields={"organisation": "Choose the organisation of the part."})
    return first


@router.post("/parts", response={201: PartDetail})
def create_part(request: Request, data: NewPart) -> PartDetail:
    """The part gets the next number of its organisation, or the one that it already has."""
    user, content = request.user, _content(data)
    organisation, category = _organisation(data.organisation), get(Category, code=data.category)
    with transaction.atomic():
        if data.kpn.strip():
            identity = revisions.PartIdentity(organisation, category, data.kpn)
            part = revisions.create_existing_part(user, identity, content)
        else:
            part = revisions.create_part(user, organisation, category, content)
        send_if_wanted(user, part.shown, data.send)
    return part_detail(user, part.kpn)


class DraftValue(BaseModel):
    parameter: ParameterInfo
    text: str  # as it was entered
    approved: str | None  # the readable approved value, if the draft says something else


class PartDraft(BaseModel):
    """What the edit page starts from. Nothing is stored before it is saved."""

    kpn: str
    organisation: NamedRef
    category: str
    category_name: str
    can_identify: bool  # number, category and organisation can still be corrected
    source: UUID  # the revision shown here, and its version: send both back
    version: int
    is_draft: bool
    number: int
    description: str
    notes: str
    values: list[DraftValue]
    change_reason: str
    needs_reason: bool
    approved_number: int | None
    # Set if the draft says something else.
    approved_description: str | None
    approved_notes: str | None
    move: Move | None  # if a reviewer returned it, this says why


def _different(text: str, approved: str) -> str | None:
    return None if text == approved else approved


@router.get("/parts/{number:kpn}/draft", response=PartDraft)
def get_part_draft(request: Request, kpn: str) -> PartDraft:
    require(request.user, Privilege.PART_DRAFT)
    part = find_part(kpn)
    source = revisions.editable_revision(part)
    is_draft = source.is_open
    # Without a draft or without an approved revision, there is nothing to compare with.
    approved = part.shown if part.current_id and is_draft else source
    beside = {row.parameter.pk: row.shown for row in value_rows(approved)}
    returned = last_move(source) if is_draft else None
    return PartDraft(
        kpn=part.kpn,
        organisation=organisation_ref(part.organisation),
        category=part.category.code,
        category_name=part.category.name,
        can_identify=revisions.can_identify(request.user, part),
        source=source.pk,
        version=source.version,
        is_draft=is_draft,
        number=source.number,
        description=source.description,
        notes=source.notes,
        values=[
            DraftValue(
                parameter=parameter_info(row.parameter),
                text=row.text,
                approved=_different(row.shown, beside.get(row.parameter.pk, "")),
            )
            for row in value_rows(source)
            if row.parameter.active
        ],
        change_reason=source.change_reason if is_draft else "",
        needs_reason=bool(source.change_reason) or not is_draft,
        approved_number=approved.number if approved != source else None,
        approved_description=_different(source.description, approved.description),
        approved_notes=_different(source.notes, approved.notes),
        move=move(returned) if returned and returned.step == Step.RETURNED else None,
    )


class PartIdentityData(BaseModel):
    organisation: UUID
    category: str  # its code
    kpn: str


class PartChange(PartContentData):
    source: UUID
    version: int
    identity: PartIdentityData | None = None  # to correct it, see can_identify
    reason: str = ""
    send: SendForApproval | None = None


@router.put("/parts/{number:kpn}/draft", response=PartDetail)
def save_part_draft(request: Request, kpn: str, data: PartChange) -> PartDetail:
    """Changes the draft. An approved part gets a new revision and stays valid meanwhile."""
    part, identity = find_part(kpn), None
    if data.identity:
        identity = revisions.PartIdentity(
            organisation=get(Organisation, pk=data.identity.organisation),
            category=get(Category, code=data.identity.category),
            kpn=data.identity.kpn,
        )
    with transaction.atomic():
        revision = revisions.change_part(
            request.user,
            part,
            data.source,
            data.version,
            _content(data),
            identity=identity,
            reason=data.reason,
        )
        send_if_wanted(request.user, revision, data.send)
    return part_detail(request.user, revision.part.kpn)


# --- Do not use ------------------------------------------------------------


class StopUsing(Reason):
    replaced_by: str = ""  # a part number


@router.post("/parts/{number:kpn}/do-not-use", response=PartDetail)
def stop_using_part(request: Request, kpn: str, data: StopUsing) -> PartDetail:
    """Warns in every BOM. What is approved and built stays as it is."""
    revisions.stop_using(
        request.user, find_part(kpn), reason=data.reason, replaced_by=data.replaced_by
    )
    return part_detail(request.user, kpn)


@router.post("/parts/{number:kpn}/use-again", response=PartDetail)
def use_part_again(request: Request, kpn: str, data: Reason) -> PartDetail:
    revisions.use_again(request.user, find_part(kpn), reason=data.reason)
    return part_detail(request.user, kpn)


# --- Where it is used ------------------------------------------------------


class UsedInProduct(ProductRef):
    quantity: str  # pieces in one product


class UsedOnPcb(BaseModel):
    pcb: NamedRef
    revision: PcbRevisionRef
    quantity: str  # pieces on one board
    references: str
    replaced: bool  # there is a newer release
    products: list[UsedInProduct]


class PartUsage(BaseModel):
    on_pcbs: list[UsedOnPcb]
    directly: list[UsedInProduct]  # without a PCB
    # How many there are, whether they are listed or not.
    replaced: int  # revisions
    discontinued: int  # products


def _in_product(row: InProduct) -> UsedInProduct:
    return UsedInProduct(**dict(product_ref(row.product)), quantity=plain(row.quantity))


@router.get("/parts/{number:kpn}/usage", response=PartUsage)
def get_part_usage(
    request: Request, kpn: str, replaced: bool = False, discontinued: bool = False
) -> PartUsage:
    """What is current. Replaced revisions and discontinued products are listed if wanted."""
    require(request.user, Privilege.PART_VIEW)
    require(request.user, Privilege.PRODUCT_VIEW)
    found = where_used(find_part(kpn).kpn, replaced=replaced, discontinued=discontinued)
    return PartUsage(
        on_pcbs=[
            UsedOnPcb(
                pcb=NamedRef(id=row.revision.pcb.pk, name=row.revision.pcb.name),
                revision=revision_ref(row.revision),
                quantity=plain(row.quantity),
                references=row.designators,
                replaced=row.replaced,
                products=[_in_product(inside) for inside in row.products],
            )
            for row in found.on_pcbs
        ],
        directly=[_in_product(row) for row in found.directly],
        replaced=found.replaced,
        discontinued=found.discontinued,
    )


# --- History ---------------------------------------------------------------


class PartRevisionRow(BaseModel):
    id: UUID
    number: int
    state: State
    replaced: bool  # by a newer approved revision
    description: str
    change_reason: str
    created_at: datetime
    created_by: PersonRef
    decided_at: datetime | None
    decided_by: PersonRef | None
    decision_note: str
    comments: int


@router.get("/parts/{number:kpn}/revisions", response=list[PartRevisionRow])
def list_part_revisions(request: Request, kpn: str) -> list[PartRevisionRow]:
    require(request.user, Privilege.PART_VIEW)
    part = find_part(kpn)
    rows: QuerySet[PartRevision] = part.revisions.select_related("created_by", "decided_by")
    comments = comment_counts(PartRevision.AUDIT_TYPE, [row.pk for row in rows])
    return [
        PartRevisionRow(
            id=row.pk,
            number=row.number,
            state=State(row.state),
            replaced=row.is_approved and row.pk != part.current_id,
            description=row.description,
            change_reason=row.change_reason,
            created_at=row.created_at,
            created_by=person(row.created_by),
            decided_at=row.decided_at,
            decided_by=person_or_none(row.decided_by),
            decision_note=row.decision_note,
            comments=comments.get(row.pk, 0),
        )
        for row in rows
    ]


@router.get("/parts/{number:kpn}/history", response=Page[AuditEntry])
def get_part_history(request: Request, kpn: str, query: Query[PageQuery]) -> Page[AuditEntry]:
    """Also of its MPNs and its CAD data."""
    require(request.user, Privilege.PART_VIEW)
    part = find_part(kpn)
    return history(request.user, events_of_part(part) | cad_events_of_part(part), query)
