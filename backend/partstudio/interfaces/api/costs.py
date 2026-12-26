"""What the parts of a board or product cost, and what was really paid."""

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from django.http import HttpResponse
from django.utils import timezone
from ninja import Query, Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.pricing import purchases
from partstudio.domain.pricing.cost import Choice, Cost, CostLine, PriceSource, Total, calculate
from partstudio.domain.pricing.models import Purchase
from partstudio.domain.products.models import Product
from partstudio.domain.products.usage import Board, Need, boards_of, needs_of, product_needs
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import (
    BomPlace,
    MpnRef,
    PcbRevisionRef,
    PersonRef,
    Reason,
    bom_places,
    money,
    mpn_ref,
    person,
    revision_ref,
)
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.offers import Currency
from partstudio.interfaces.api.pcbs import find_revision
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Costs"])

USUAL_UNITS = (10, 100, 1000, 10_000)
MOST_UNITS = 1_000_000


class CostQuery(BaseModel):
    units: int = Field(100, ge=1, le=MOST_UNITS)
    source: list[PriceSource] = Field(default_factory=lambda: list(PriceSource))


class CostChoice(BaseModel):
    """Buying one amount from one supplier."""

    source: PriceSource
    supplier: str
    offer: UUID | None
    mpn: MpnRef | None  # if the price is for an MPN
    expired: bool
    amount: str  # more than needed if that is cheaper, or if the minimum is higher
    left_over: str
    price: str  # for one piece
    total: str


class CostRow(BaseModel):
    kpn: str
    known: bool
    description: str
    places: list[BomPlace]
    need: str  # for all units
    choices: list[CostChoice]  # the best first


class UnitsTotal(BaseModel):
    units: int
    total: str
    each: str
    missing: int  # lines without a price


class PartsCost(BaseModel):
    units: int
    sources: list[PriceSource]
    currency: str
    totals: list[UnitsTotal]  # for usual quantities and the chosen one
    lines: list[CostRow]
    expired: int  # lines whose best price is from an expired offer
    without_rate: list[str]  # currencies of prices that could not be used


def _choice(way: Choice) -> CostChoice:
    option = way.option
    return CostChoice(
        source=option.source,
        supplier=option.supplier,
        offer=option.offer.pk if option.offer else None,
        mpn=mpn_ref(option.item) if option.item else None,
        expired=option.expired,
        amount=plain(way.amount),
        left_over=plain(way.amount - way.need),
        price=money(way.price),
        total=money(way.total),
    )


def _line(line: CostLine, units: int) -> CostRow:
    return CostRow(
        kpn=line.need.kpn,
        known=line.part is not None,
        description=line.part.shown.description if line.part else line.need.description,
        places=bom_places(line.need),
        need=plain(line.need.quantity * units),
        choices=[_choice(way) for way in line.choices],
    )


def _total(total: Total) -> UnitsTotal:
    return UnitsTotal(
        units=total.units,
        total=money(total.total),
        each=money(total.each),
        missing=total.missing,
    )


def _calculate(user: User, needs: Iterable[Need], query: CostQuery) -> Cost:
    return calculate(user, needs, query.units, sources=query.source)


def _parts_cost(cost: Cost) -> PartsCost:
    return PartsCost(
        units=cost.units,
        sources=list(cost.sources),
        currency=cost.currency,
        totals=[_total(cost.total_for(n)) for n in sorted({*USUAL_UNITS, cost.units})],
        lines=[_line(line, cost.units) for line in cost.lines],
        expired=cost.expired,
        without_rate=cost.no_rate,
    )


# --- PCB revisions ---------------------------------------------------------


class PurchaseRow(BaseModel):
    """What was paid for assembled boards, beside the calculated parts."""

    id: UUID
    supplier: str
    reference: str
    ordered_on: date
    quantity: int
    price: str  # for one board
    currency: str
    parts: str  # what the parts of one board cost now, in the company's currency
    missing: int  # lines without a price
    difference: str | None  # assembly and everything else
    created_by: PersonRef


class BoardCost(BaseModel):
    cost: PartsCost
    purchases: list[PurchaseRow]
    can_add_purchase: bool


@router.get("/pcb-revisions/{uuid:revision_id}/cost", response=BoardCost)
def get_board_cost(request: Request, revision_id: UUID, query: Query[CostQuery]) -> BoardCost:
    """Only parts. Bare PCBs, assembly and testing are not included."""
    require(request.user, Privilege.PRODUCT_VIEW)
    require(request.user, Privilege.COST_VIEW)
    revision = find_revision(revision_id)
    cost = _calculate(request.user, needs_of([Board(revision)]), query)
    paid = purchases.compare_purchases(request.user, revision, cost)
    return BoardCost(
        cost=_parts_cost(cost),
        purchases=[
            PurchaseRow(
                id=row.purchase.pk,
                supplier=row.purchase.supplier,
                reference=row.purchase.reference,
                ordered_on=row.purchase.ordered_on,
                quantity=row.purchase.quantity,
                price=plain(row.purchase.price),
                currency=row.purchase.currency,
                parts=money(row.parts),
                missing=row.missing,
                difference=money(row.difference) if row.difference is not None else None,
                created_by=person(row.purchase.created_by),
            )
            for row in paid
        ],
        can_add_purchase=revision.is_approved and request.user.may(Privilege.COST_EDIT),
    )


class NewPurchase(BaseModel):
    supplier: str
    quantity: int = Field(ge=1)
    price: Decimal = Field(gt=0, max_digits=14, decimal_places=4)  # for one board
    currency: Currency
    reference: str = ""
    ordered_on: date = Field(default_factory=timezone.localdate)


@router.post("/pcb-revisions/{uuid:revision_id}/purchases", response={204: None})
def add_purchase(request: Request, revision_id: UUID, data: NewPurchase) -> HttpResponse:
    """What was really paid for boards of a released revision."""
    require(request.user, Privilege.PRODUCT_VIEW)
    details = purchases.PurchaseDetails(**dict(data))
    purchases.add_purchase(request.user, find_revision(revision_id), details)
    return HttpResponse(status=204)


@router.post("/purchases/{uuid:purchase_id}/remove", response={204: None})
def remove_purchase(request: Request, purchase_id: UUID, data: Reason) -> HttpResponse:
    purchase = get(Purchase, pk=purchase_id)
    purchases.remove_purchase(request.user, purchase, reason=data.reason)
    return HttpResponse(status=204)


# --- Products --------------------------------------------------------------


class LastPurchase(BaseModel):
    pcb: NamedRef
    revision: PcbRevisionRef
    quantity: int  # in one product
    supplier: str | None  # nothing: no purchase is known
    ordered_on: date | None
    price: str | None  # for one board
    currency: str | None
    total: str | None  # for one product, in the company's currency


class ProductCost(BaseModel):
    cost: PartsCost
    boards: list[LastPurchase]
    boards_total: str | None  # only if every board has a known price


def _last(rows: Sequence[purchases.PaidBoard]) -> list[LastPurchase]:
    return [
        LastPurchase(
            pcb=NamedRef(id=row.board.revision.pcb.pk, name=row.board.revision.pcb.name),
            revision=revision_ref(row.board.revision),
            quantity=row.board.quantity,
            supplier=row.purchase.supplier if row.purchase else None,
            ordered_on=row.purchase.ordered_on if row.purchase else None,
            price=plain(row.purchase.price) if row.purchase else None,
            currency=row.purchase.currency if row.purchase else None,
            total=money(row.total) if row.total is not None else None,
        )
        for row in rows
    ]


@router.get("/products/{uuid:product_id}/cost", response=ProductCost)
def get_product_cost(request: Request, product_id: UUID, query: Query[CostQuery]) -> ProductCost:
    require(request.user, Privilege.PRODUCT_VIEW)
    require(request.user, Privilege.COST_VIEW)
    product = get(Product, pk=product_id)
    cost = _calculate(request.user, product_needs(product), query)
    boards = purchases.last_purchases(request.user, boards_of(product), cost)
    totals = [row.total for row in boards if row.total is not None]
    complete = bool(boards) and len(totals) == len(boards)
    return ProductCost(
        cost=_parts_cost(cost),
        boards=_last(boards),
        boards_total=money(sum(totals, Decimal(0))) if complete else None,
    )
