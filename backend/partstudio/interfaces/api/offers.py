"""Offers and price lists that people received."""

from collections.abc import Sequence
from datetime import date
from typing import Literal
from uuid import UUID

from django.db.models import QuerySet
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from ninja import File, Form, Query, Router, UploadedFile
from pydantic import BaseModel, Field

from partstudio.core.errors import Missing
from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import Part
from partstudio.domain.pricing import offers
from partstudio.domain.pricing.models import Offer, OfferKind, OfferPrice
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import MpnRef, PersonRef, Reason, mpn_ref, person
from partstudio.interfaces.api.files import content_of, name_of, send_file
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Prices"])

type Currency = Literal["EUR", "USD", "GBP", "CHF", "CNY", "JPY"]


class PriceBreak(BaseModel):
    quantity: str  # the smallest one for this price
    price: str  # for one piece


class OfferInfo(BaseModel):
    id: UUID
    kind: OfferKind
    supplier: str
    reference: str
    offered_on: date
    valid_until: date | None
    expired: bool
    currency: str
    file_name: str | None  # of a price list


def _info(offer: Offer) -> OfferInfo:
    return OfferInfo(
        id=offer.pk,
        kind=OfferKind(offer.kind),
        supplier=offer.supplier,
        reference=offer.reference,
        offered_on=offer.offered_on,
        valid_until=offer.valid_until,
        expired=offer.expired,
        currency=offer.currency,
        file_name=offer.file_name if offer.file_id else None,
    )


# --- For one part or MPN ---------------------------------------------------


class OfferRow(OfferInfo):
    prices: list[PriceBreak]
    replaced: bool  # the same supplier made a newer one


def _breaks(prices: Sequence[OfferPrice]) -> list[PriceBreak]:
    return [PriceBreak(quantity=str(one.quantity), price=plain(one.price)) for one in prices]


def _rows(found: Sequence[offers.OfferFor]) -> list[OfferRow]:
    return [
        OfferRow(**dict(_info(row.offer)), prices=_breaks(row.prices), replaced=row.replaced)
        for row in found
    ]


class NewPrice(BaseModel):
    quantity: int = Field(ge=1)
    price: str  # as typed, with a point or a comma


class OfferData(BaseModel):
    supplier: str
    currency: Currency
    kind: OfferKind = OfferKind.OFFER
    reference: str = ""
    offered_on: date = Field(default_factory=timezone.localdate)
    valid_until: date | None = None
    per: int = Field(1, ge=1, le=1_000_000)  # the prices are for this many pieces


class NewOffer(OfferData):
    prices: list[NewPrice]


def _details(data: OfferData) -> offers.OfferDetails:
    return offers.OfferDetails(
        supplier=data.supplier,
        currency=data.currency,
        kind=data.kind,
        reference=data.reference,
        offered_on=data.offered_on,
        valid_until=data.valid_until,
    )


def _part(kpn: str) -> Part:
    return get(Part, kpn__iexact=kpn)


def _mpn(pk: UUID) -> ManufacturerPart:
    return get(ManufacturerPart.objects.select_related("manufacturer"), pk=pk)


def _add(request: Request, target: offers.Target, data: NewOffer) -> list[OfferRow]:
    prices = [(one.quantity, one.price) for one in data.prices]
    offers.add_offer(request.user, target, _details(data), prices=prices, per=data.per)
    return _rows(offers.offers_for(request.user, target))


@router.get("/parts/{number:kpn}/offers", response=list[OfferRow])
def list_part_offers(request: Request, kpn: str) -> list[OfferRow]:
    """The newest first."""
    require(request.user, Privilege.COST_VIEW)
    return _rows(offers.offers_for(request.user, _part(kpn)))


@router.post("/parts/{number:kpn}/offers", response={201: list[OfferRow]})
def add_part_offer(request: Request, kpn: str, data: NewOffer) -> list[OfferRow]:
    require(request.user, Privilege.COST_EDIT)
    return _add(request, _part(kpn), data)


@router.get("/mpns/{uuid:mpn_id}/offers", response=list[OfferRow])
def list_mpn_offers(request: Request, mpn_id: UUID) -> list[OfferRow]:
    require(request.user, Privilege.COST_VIEW)
    return _rows(offers.offers_for(request.user, _mpn(mpn_id)))


@router.post("/mpns/{uuid:mpn_id}/offers", response={201: list[OfferRow]})
def add_mpn_offer(request: Request, mpn_id: UUID, data: NewOffer) -> list[OfferRow]:
    require(request.user, Privilege.COST_EDIT)
    return _add(request, _mpn(mpn_id), data)


# --- One offer -------------------------------------------------------------


class OfferDetail(OfferInfo):
    created_by: PersonRef
    skipped: list[str]  # rows of the file that were not stored, and why
    prices: int
    can_remove: bool


class PricedItem(BaseModel):
    """A price of an offer, for a part or for an MPN."""

    kpn: str | None
    mpn: MpnRef | None
    quantity: int
    price: str


def _find(pk: UUID) -> Offer:
    current = Offer.objects.filter(removed_at=None).select_related("created_by", "file")
    return get(current, pk=pk)


@router.get("/offers/{uuid:offer_id}", response=OfferDetail)
def get_offer(request: Request, offer_id: UUID) -> OfferDetail:
    require(request.user, Privilege.COST_VIEW)
    offer = _find(offer_id)
    return OfferDetail(
        **dict(_info(offer)),
        created_by=person(offer.created_by),
        skipped=offer.skipped,
        prices=offer.prices.count(),
        can_remove=request.user.may(Privilege.COST_EDIT),
    )


@router.get("/offers/{uuid:offer_id}/prices", response=Page[PricedItem])
def list_offer_prices(
    request: Request, offer_id: UUID, query: Query[PageQuery]
) -> Page[PricedItem]:
    require(request.user, Privilege.COST_VIEW)
    prices: QuerySet[OfferPrice] = _find(offer_id).prices.select_related(
        "part", "manufacturer_part__manufacturer"
    )
    return page_of_rows(
        prices.order_by("part__kpn", "manufacturer_part__mpn", "quantity"),
        query,
        lambda rows: [
            PricedItem(
                kpn=row.part.kpn if row.part else None,
                mpn=mpn_ref(row.manufacturer_part) if row.manufacturer_part else None,
                quantity=row.quantity,
                price=plain(row.price),
            )
            for row in rows
        ],
    )


@router.get("/offers/{uuid:offer_id}/file", response={200: None})
def get_offer_file(request: Request, offer_id: UUID) -> FileResponse:
    require(request.user, Privilege.COST_VIEW)
    offer = _find(offer_id)
    if offer.file is None:
        raise Missing("This offer was typed in, so there is no file.")
    return send_file(offer.file, offer.file_name)


@router.post("/offers/{uuid:offer_id}/remove", response={204: None})
def remove_offer(request: Request, offer_id: UUID, data: Reason) -> HttpResponse:
    """For offers entered by mistake. A newer one of the same supplier replaces it by itself."""
    offers.remove_offer(request.user, _find(offer_id), reason=data.reason)
    return HttpResponse(status=204)


# --- Price lists -----------------------------------------------------------


class PriceListRow(OfferInfo):
    mpns: int  # with a price
    parts: int


def _lists(rows: Sequence[Offer]) -> list[PriceListRow]:
    covered = offers.covered(rows)
    return [
        PriceListRow(
            **dict(_info(row)),
            mpns=covered.get(row.pk, (0, 0))[0],
            parts=covered.get(row.pk, (0, 0))[1],
        )
        for row in rows
    ]


@router.get("/price-lists", response=Page[PriceListRow])
def list_price_lists(request: Request, query: Query[PageQuery]) -> Page[PriceListRow]:
    require(request.user, Privilege.COST_VIEW)
    return page_of_rows(offers.price_lists(request.user), query, _lists)


class NewPriceList(OfferData):
    decimal_comma: bool = False


@router.post("/price-lists", response={201: OfferInfo})
def import_price_list(
    request: Request, data: Form[NewPriceList], file: File[UploadedFile]
) -> OfferInfo:
    """Rows go to the MPN if they name one, otherwise to the part."""
    offer = offers.import_price_list(
        request.user,
        _details(data),
        name=name_of(file),
        upload=content_of(file),
        decimal_comma=data.decimal_comma,
        per=data.per,
    )
    return _info(offer)


@router.get("/suppliers", response=list[str])
def list_suppliers(request: Request) -> list[str]:
    """Names that were used before, so nobody types a second spelling."""
    require(request.user, Privilege.COST_VIEW)
    return offers.known_suppliers()
