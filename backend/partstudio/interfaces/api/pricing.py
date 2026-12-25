"""Distributor prices, the settings of the distributors, and exchange rates."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from django.conf import settings
from django.http import HttpResponse
from ninja import Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.pricing import distributors, rates
from partstudio.domain.pricing.models import ExchangeRate, Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.offers import PriceBreak
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Prices"])


# --- Prices for one MPN ----------------------------------------------------


class DistributorArticle(BaseModel):
    sku: str
    url: str
    seller: str  # empty if it is the distributor itself
    maker: str  # only if the distributor uses another name for the manufacturer
    packaging: str
    stock: int | None
    currency: str
    prices: list[PriceBreak]


class DistributorAnswer(BaseModel):
    distributor: str
    fetched_at: datetime | None  # nothing: not asked yet
    error: str
    articles: list[DistributorArticle]


class DistributorPrices(BaseModel):
    answers: list[DistributorAnswer]
    missing: bool  # some distributors were not asked yet
    turned_off: list[str]  # only for people who can turn them on


def _article(found: Found) -> DistributorArticle:
    return DistributorArticle(
        sku=found.sku,
        url=found.url,
        seller=found.seller,
        maker=found.maker,
        packaging=found.packaging,
        stock=found.stock,
        currency=found.currency,
        prices=[PriceBreak(quantity=str(n), price=price) for n, price in found.breaks],
    )


def _prices(user: User, mpn_id: UUID, ask: Literal["", "missing", "all"]) -> DistributorPrices:
    require(user, Privilege.PART_VIEW)
    item = get(ManufacturerPart.objects.select_related("manufacturer"), pk=mpn_id)
    answers = distributors.get_prices(user, item, ask=ask)
    hidden = not user.may(Privilege.PRICE_MANAGE) or item.custom_made
    return DistributorPrices(
        answers=[
            DistributorAnswer(
                distributor=answer.provider.name,
                fetched_at=answer.fetched_at,
                error=answer.error,
                articles=[_article(offer) for offer in answer.offers],
            )
            for answer in answers
        ],
        missing=any(answer.fetched_at is None and not answer.error for answer in answers),
        turned_off=[] if hidden else [one.name for one in distributors.turned_off()],
    )


@router.get("/mpns/{uuid:mpn_id}/distributor-prices", response=DistributorPrices)
def get_distributor_prices(request: Request, mpn_id: UUID) -> DistributorPrices:
    """What is kept from earlier. This never asks a distributor."""
    return _prices(request.user, mpn_id, "")


@router.post("/mpns/{uuid:mpn_id}/distributor-prices", response=DistributorPrices)
def fetch_distributor_prices(
    request: Request, mpn_id: UUID, ask: Literal["missing", "all"] = "missing"
) -> DistributorPrices:
    """Ask the distributors whose prices are not kept, or all of them again."""
    return _prices(request.user, mpn_id, ask)


# --- Settings of the distributors ------------------------------------------


class PriceProvider(BaseModel):
    code: str
    name: str
    enabled: bool
    cache_hours: int  # 0 keeps nothing
    has_keys: bool
    keys: list[str]  # names of the settings that hold them
    portal: str  # where to get them
    note: str


def _provider(provider: Provider) -> PriceProvider:
    connection = CONNECTIONS.get(provider.code)
    return PriceProvider(
        code=provider.code,
        name=provider.name,
        enabled=provider.enabled,
        cache_hours=provider.cache_hours,
        has_keys=distributors.can_connect(provider),
        keys=list(connection.keys) if connection else [],
        portal=connection.portal if connection else "",
        note=connection.note if connection else "",
    )


@router.get("/price-providers", response=list[PriceProvider])
def list_price_providers(request: Request) -> list[PriceProvider]:
    require(request.user, Privilege.PRICE_MANAGE)
    return [_provider(one) for one in Provider.objects.all()]


class PriceProviderChange(BaseModel):
    enabled: bool
    cache_hours: int = Field(ge=0, le=8760)


@router.put("/price-providers/{code}", response=PriceProvider)
def update_price_provider(request: Request, code: str, data: PriceProviderChange) -> PriceProvider:
    provider = get(Provider, pk=code)
    return _provider(distributors.configure(request.user, provider, **dict(data)))


@router.post("/price-providers/{code}/check", response={204: None})
def check_price_provider(request: Request, code: str) -> HttpResponse:
    """Ask for a very common part, to see whether the access keys work."""
    distributors.check(request.user, get(Provider, pk=code))
    return HttpResponse(status=204)


# --- Exchange rates --------------------------------------------------------


class CurrencyRate(BaseModel):
    currency: str
    rate: str | None  # for one unit of the company's currency; nothing: not known
    published_on: date | None
    old: bool


class ExchangeRates(BaseModel):
    base: str
    rates: list[CurrencyRate]
    turned_on: bool


def _rates() -> ExchangeRates:
    known = ExchangeRate.objects.in_bulk()
    found = [(code, known.get(code)) for code in rates.foreign_currencies()]
    return ExchangeRates(
        base=settings.COST_CURRENCY,
        rates=[
            CurrencyRate(
                currency=code,
                rate=plain(rate.rate) if rate else None,
                published_on=rate.published_on if rate else None,
                old=rate is not None and rates.is_old(rate),
            )
            for code, rate in found
        ],
        turned_on=bool(settings.EXCHANGE_RATES_URL),
    )


@router.get("/exchange-rates", response=ExchangeRates)
def get_exchange_rates(request: Request) -> ExchangeRates:
    require(request.user, Privilege.PRICE_MANAGE)
    return _rates()


@router.post("/exchange-rates/refresh", response=ExchangeRates)
def refresh_exchange_rates(request: Request) -> ExchangeRates:
    """Ask the European Central Bank now. A job does the same every day."""
    rates.refresh(request.user)
    return _rates()
