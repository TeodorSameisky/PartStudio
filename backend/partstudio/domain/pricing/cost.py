"""What the parts of a BOM cost, from the cheapest usable price of every line.

Nothing here is stored, because the prices of distributors change and expire.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db import models
from django.db.models import Q

from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.avl import approved_mpns
from partstudio.domain.parts.models import Part
from partstudio.domain.pricing.distributors import kept_prices
from partstudio.domain.pricing.models import Offer, OfferPrice
from partstudio.domain.pricing.rates import company_currency, exchange_rates
from partstudio.domain.products.bom import parts_by_kpn
from partstudio.domain.products.usage import Need
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


class PriceSource(models.TextChoices):
    """Where prices come from. The first two are the kinds of an offer."""

    OFFER = "offer", "Offers for MPNs and KPNs"
    EMS = "ems", "EMS prices"
    DISTRIBUTOR = "distributor", "Distributor prices"


@dataclass(frozen=True)
class Option:
    """One supplier's price breaks for a part, in the company's currency."""

    source: PriceSource
    supplier: str
    breaks: tuple[tuple[Decimal, Decimal], ...]  # smallest quantity and price for one piece
    offer: Offer | None = None
    item: ManufacturerPart | None = None  # if the price is for an MPN
    expired: bool = False

    def best(self, need: Decimal) -> "Choice":
        """The cheapest way to get the needed pieces, which can mean buying more."""
        ways = [
            (max(need, quantity) * price, max(need, quantity), price)
            for quantity, price in self.breaks
        ]
        total, amount, price = min(ways)
        return Choice(self, need=need, amount=amount, price=price, total=total)


@dataclass(frozen=True)
class Choice:
    """Buying one amount from one supplier."""

    option: Option
    need: Decimal
    amount: Decimal  # more than needed if that is cheaper or the minimum is higher
    price: Decimal  # for one piece
    total: Decimal


@dataclass
class CostLine:
    need: Need  # for one unit
    part: Part | None = None
    options: list[Option] = field(default_factory=list)
    choices: list[Choice] = field(default_factory=list)  # for all units, the best first

    @property
    def best(self) -> Choice | None:
        return self.choices[0] if self.choices else None

    def choose(self, units: int, sources: Collection[PriceSource]) -> list[Choice]:
        need = self.need.quantity * units
        ways = [option.best(need) for option in self.options if option.source in sources]
        return sorted(ways, key=lambda way: (way.option.expired, way.total, way.amount))


@dataclass(frozen=True)
class Total:
    units: int
    total: Decimal
    missing: int  # lines without a price, which the total leaves out

    @property
    def each(self) -> Decimal:
        return self.total / self.units


@dataclass
class Cost:
    units: int
    lines: list[CostLine]
    sources: tuple[PriceSource, ...]
    currency: str
    no_rate: list[str]  # currencies of prices that could not be used

    def total_for(self, units: int) -> Total:
        """The cheapest choices when buying for this many units."""
        best = [line.choose(units, self.sources)[:1] for line in self.lines]
        total = sum((way[0].total for way in best if way), Decimal(0))
        return Total(units, total, sum(not way for way in best))

    @property
    def expired(self) -> int:
        return sum(bool(line.best and line.best.option.expired) for line in self.lines)


def calculate(
    user: User,
    needs: Iterable[Need],
    units: int,
    *,
    sources: Sequence[PriceSource] = tuple(PriceSource),
) -> Cost:
    """The cost of buying everything for this many units."""
    require(user, Privilege.COST_VIEW)
    currency = company_currency()
    lines, no_rate = _with_options(user, needs, exchange_rates(currency))
    for line in lines:
        line.choices = line.choose(units, sources)
    # Lines without a price first, then the most expensive.
    lines.sort(key=lambda line: (bool(line.best), -line.best.total if line.best else 0))
    return Cost(units, lines, tuple(sources), currency, sorted(no_rate))


def _with_options(
    user: User, needs: Iterable[Need], rates: dict[str, Decimal]
) -> tuple[list[CostLine], set[str]]:
    """Every price that can be used now, and the currencies without an exchange rate."""
    needs = list(needs)
    parts = parts_by_kpn(need.kpn for need in needs)
    items = approved_mpns(part.pk for part in parts.values())
    every = {item.pk: item for found in items.values() for item in found}
    no_rate = set[str]()
    by_part, by_item = _offered(parts.values(), every, rates, no_rate)
    _add_kept(user, every, by_item, rates, no_rate)
    lines = []
    for need in needs:
        line = CostLine(need, parts.get(need.kpn))
        if line.part:
            line.options += by_part.get(line.part.pk, [])
            for item in items.get(line.part.pk, []):
                line.options += by_item.get(item.pk, [])
        lines.append(line)
    return lines, no_rate


type Options = dict[UUID, list[Option]]


def _offered(
    parts: Iterable[Part],
    items: dict[UUID, ManufacturerPart],
    rates: dict[str, Decimal],
    no_rate: set[str],
) -> tuple[Options, Options]:
    """Offers by part and by MPN. A supplier's newest offer replaces the earlier ones."""
    prices = (
        OfferPrice.objects.filter(offer__removed_at=None)
        .filter(Q(part__in=[part.pk for part in parts]) | Q(manufacturer_part__in=list(items)))
        .select_related("offer")
        .order_by("-offer__offered_on", "-offer__created_at", "quantity")
    )
    newest: dict[object, Offer] = {}
    steps: dict[tuple[UUID | None, UUID | None, Offer], list[OfferPrice]] = {}
    for price in prices:
        offer = price.offer
        source = (price.part_id, price.manufacturer_part_id, offer.kind, offer.supplier_key)
        if newest.setdefault(source, offer) == offer:
            steps.setdefault((price.part_id, price.manufacturer_part_id, offer), []).append(price)
    by_part: Options = {}
    by_item: Options = {}
    for (part, item, offer), found in steps.items():
        if offer.currency not in rates:
            no_rate.add(offer.currency)
            continue
        rate = rates[offer.currency]
        option = Option(
            source=PriceSource(offer.kind),
            supplier=offer.supplier,
            breaks=tuple((Decimal(price.quantity), price.price / rate) for price in found),
            offer=offer,
            expired=offer.expired,
        )
        if part:
            by_part.setdefault(part, []).append(option)
        elif item:
            by_item.setdefault(item, []).append(replace(option, item=items[item]))
    return by_part, by_item


def _add_kept(
    user: User,
    items: dict[UUID, ManufacturerPart],
    by_item: Options,
    rates: dict[str, Decimal],
    no_rate: set[str],
) -> None:
    """Distributor prices that are still kept. This never asks a distributor."""
    if not user.may(Privilege.PART_VIEW):
        return
    for pk, answers in kept_prices(user, items.values()).items():
        for answer in answers:
            for found in answer.offers:
                if found.currency not in rates:
                    no_rate.add(found.currency)
                    continue
                rate = rates[found.currency]
                try:
                    breaks = tuple((Decimal(n), Decimal(price) / rate) for n, price in found.breaks)
                except InvalidOperation:
                    continue
                if not breaks:
                    continue
                supplier = answer.provider.name
                if found.seller:
                    supplier = f"{found.seller} ({supplier})"
                option = Option(PriceSource.DISTRIBUTOR, supplier, breaks, item=items[pk])
                by_item.setdefault(pk, []).append(option)
