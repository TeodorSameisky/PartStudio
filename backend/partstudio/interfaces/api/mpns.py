"""MPNs: their details, their status and the parts that use them."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.db import transaction
from django.db.models import Count
from ninja import Query, Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.domain.manufacturers import mpns
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.manufacturers.queries import find_mpns
from partstudio.domain.parts.avl import SHOWN, propose_mpn
from partstudio.domain.parts.models import MpnUse
from partstudio.domain.parts.queries import events_of_mpn
from partstudio.interfaces.api.audit import AuditEntry, history
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.avl import UsedMpn, used_mpns
from partstudio.interfaces.api.common import (
    MpnInfo,
    PersonRef,
    mpn_info,
    person,
    person_or_none,
)
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.interfaces.api.parts import find_part
from partstudio.interfaces.api.reviews import Move, SendForApproval, move, send_if_wanted
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import last_move, pending
from partstudio.platform.reviews.models import OPEN, State, Step

router = Router(tags=["MPNs"])


# --- List ------------------------------------------------------------------


class MpnRow(MpnInfo):
    checked_at: datetime | None
    check_due: bool
    used_by: int  # parts that may use it


class MpnQuery(PageQuery):
    q: str = ""
    state: Literal["", "open", "draft", "in_review", "approved", "discarded"] = ""
    status: MpnStatus | None = None
    rohs: Rohs | None = None
    custom_made: bool | None = None
    due: bool = False  # the status was not checked for a year


def _rows(items: Sequence[ManufacturerPart]) -> list[MpnRow]:
    uses = MpnUse.objects.filter(manufacturer_part__in=items, state=State.APPROVED)
    counted = uses.order_by().values("manufacturer_part").annotate(number=Count("pk"))
    used = dict(counted.values_list("manufacturer_part", "number"))
    return [
        MpnRow(
            **dict(mpn_info(item)),
            checked_at=item.checked_at,
            check_due=mpns.is_check_due(item),
            used_by=used.get(item.pk, 0),
        )
        for item in items
    ]


@router.get("/mpns", response=Page[MpnRow])
def list_mpns(request: Request, query: Query[MpnQuery]) -> Page[MpnRow]:
    """Discarded MPNs only appear when they are asked for."""
    require(request.user, Privilege.PART_VIEW)
    items = find_mpns(
        query=query.q.strip(),
        state="" if query.state == "open" else query.state,
        status=query.status or "",
        rohs=query.rohs or "",
        custom_made=query.custom_made,
        due=query.due,
    )
    if query.state == "open":
        items = items.filter(state__in=OPEN)
    return page_of_rows(items, query, _rows)


# --- One MPN ---------------------------------------------------------------


class StatusCheck(BaseModel):
    """Who found out about the status, when and where."""

    status: MpnStatus
    last_buy_date: date | None
    source: str
    at: datetime
    by: PersonRef


class PartOfMpn(UsedMpn):
    kpn: str
    description: str


class MpnDetail(MpnInfo):
    manufacturer_id: UUID
    notes: str
    version: int
    created_at: datetime
    created_by: PersonRef
    decided_at: datetime | None
    decided_by: PersonRef | None
    decision_note: str
    pending: list[PersonRef]
    move: Move | None  # if it was returned
    check_due: bool
    last_check: StatusCheck | None
    parts: list[PartOfMpn]
    can_edit: bool
    can_restore: bool


def _find(pk: UUID) -> ManufacturerPart:
    items = ManufacturerPart.objects.select_related("manufacturer", "created_by", "decided_by")
    return get(items, pk=pk)


def _last_check(item: ManufacturerPart) -> StatusCheck | None:
    found = item.status_history.select_related("by").first()
    if found is None:
        return None
    return StatusCheck(
        status=MpnStatus(found.status),
        last_buy_date=found.last_buy_date,
        source=found.source,
        at=found.at,
        by=person(found.by),
    )


def _detail(user: User, pk: UUID) -> MpnDetail:
    item = _find(pk)
    may_edit = user.may(Privilege.SOURCE_DRAFT)
    moved = last_move(item) if item.state == State.DRAFT else None
    uses = item.uses.filter(state__in=[State.IN_REVIEW, State.APPROVED])
    rows = list(uses.select_related(*SHOWN, "part__shown").order_by("part__kpn"))
    return MpnDetail(
        **dict(mpn_info(item)),
        manufacturer_id=item.manufacturer.pk,
        notes=item.notes,
        version=item.version,
        created_at=item.created_at,
        created_by=person(item.created_by),
        decided_at=item.decided_at,
        decided_by=person_or_none(item.decided_by),
        decision_note=item.decision_note,
        pending=[person(one) for one in pending(item)],
        move=move(moved) if moved and moved.step == Step.RETURNED else None,
        check_due=mpns.is_check_due(item),
        last_check=_last_check(item),
        parts=[
            PartOfMpn(
                **dict(used),
                kpn=use.part.kpn,
                description=use.part.shown.description,
            )
            for use, used in zip(rows, used_mpns(user, rows), strict=True)
        ],
        can_edit=may_edit and item.state in (State.DRAFT, State.APPROVED),
        can_restore=may_edit and item.state == State.DISCARDED,
    )


@router.get("/mpns/{uuid:mpn_id}", response=MpnDetail)
def get_mpn(request: Request, mpn_id: UUID) -> MpnDetail:
    require(request.user, Privilege.PART_VIEW)
    return _detail(request.user, mpn_id)


# --- Entering and changing -------------------------------------------------


class NewStatusCheck(BaseModel):
    status: MpnStatus
    source: str = Field("", max_length=300)  # where it was checked
    last_buy_date: date | None = None


class MpnData(BaseModel):
    manufacturer: str
    mpn: str
    description: str = ""
    datasheet_url: str = ""
    rohs: Rohs = Rohs.UNKNOWN
    custom_made: bool = False
    notes: str = ""


class MpnEntry(MpnData):
    confirmed: bool = False  # the person has seen the doubts
    check: NewStatusCheck | None = None
    send: SendForApproval | None = None


class NewMpn(MpnEntry):
    # The number of a part, to propose the MPN for it in the same step.
    for_part: str = ""
    restriction: str = ""


class MpnChange(MpnEntry):
    version: int
    reason: str = ""


def _details(data: MpnData) -> mpns.MpnDetails:
    return mpns.MpnDetails(
        manufacturer=data.manufacturer,
        mpn=data.mpn,
        description=data.description,
        datasheet_url=data.datasheet_url,
        rohs=data.rohs,
        custom_made=data.custom_made,
        notes=data.notes,
    )


def _finish(user: User, item: ManufacturerPart, data: MpnEntry) -> None:
    if data.check:
        item = mpns.set_status(user, item, **dict(data.check))
    send_if_wanted(user, item, data.send)


@router.post("/mpns", response={201: MpnDetail})
def create_mpn(request: Request, data: NewMpn) -> MpnDetail:
    """An unusual manufacturer or MPN has to be confirmed first."""
    with transaction.atomic():
        item = mpns.create_mpn(request.user, _details(data), confirmed=data.confirmed)
        _finish(request.user, item, data)
        if data.for_part:
            part = find_part(data.for_part)
            propose_mpn(request.user, part, item, restriction=data.restriction)
    return _detail(request.user, item.pk)


@router.put("/mpns/{uuid:mpn_id}", response=MpnDetail)
def update_mpn(request: Request, mpn_id: UUID, data: MpnChange) -> MpnDetail:
    with transaction.atomic():
        item = mpns.update_mpn(
            request.user,
            _find(mpn_id),
            data.version,
            _details(data),
            reason=data.reason,
            confirmed=data.confirmed,
        )
        _finish(request.user, item, data)
    return _detail(request.user, mpn_id)


@router.post("/mpns/{uuid:mpn_id}/status-checks", response=MpnDetail)
def check_mpn_status(request: Request, mpn_id: UUID, data: NewStatusCheck) -> MpnDetail:
    """Counts at once for every part that uses the MPN."""
    mpns.set_status(request.user, _find(mpn_id), **dict(data))
    return _detail(request.user, mpn_id)


@router.get("/mpns/{uuid:mpn_id}/history", response=Page[AuditEntry])
def get_mpn_history(request: Request, mpn_id: UUID, query: Query[PageQuery]) -> Page[AuditEntry]:
    require(request.user, Privilege.PART_VIEW)
    return history(request.user, events_of_mpn(_find(mpn_id)), query)
