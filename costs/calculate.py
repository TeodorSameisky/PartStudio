"""What the parts of a BOM cost, from the cheapest usable price of every line.

Nothing here is stored: distributor prices may only be kept in their cache.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db.models import Q

from costs.models import Quote, QuotePrice
from costs.rates import exchange_rates
from parts.models import Part
from parts.search import find_parts
from prices.models import CachedPrice
from prices.services import connected, delete_expired
from sources.models import ApprovedSource

DISTRIBUTOR = "distributor"
SOURCES = {
    Quote.Kind.OFFER.value: "Offers for MPNs and KPNs",
    Quote.Kind.EMS.value: "EMS prices",
    DISTRIBUTOR: "Distributor prices",
}


def money(value, most=2):
    """At least two decimals, and more only where a small price needs them."""
    text = f"{value:,.{most}f}"
    if most > 2:
        whole, _, digits = text.partition(".")
        text = f"{whole}.{digits.rstrip('0').ljust(2, '0')}"
    return text


@dataclass(frozen=True)
class Offer:
    """One supplier's price breaks for one line, in the company's currency."""

    source: str
    label: str
    supplier: str
    breaks: tuple  # (quantity, price for one piece)
    quote: Quote | None = None
    item: object = None  # the MPN, if the price is for one
    expired: bool = False

    def best(self, need):
        """The cheapest way to get the needed pieces, which can mean buying more."""
        ways = [(max(need, quantity) * price, max(need, quantity), price)
                for quantity, price in self.breaks]  # fmt: skip
        total, amount, price = min(ways)
        return Choice(self, total, amount, price, need)


@dataclass(frozen=True)
class Choice:
    offer: Offer
    total: Decimal
    amount: Decimal
    price: Decimal
    need: Decimal

    @property
    def shown_need(self):
        return format(self.need.normalize(), "f")

    @property
    def shown_price(self):
        return money(self.price, 6)

    @property
    def shown_total(self):
        return money(self.total)

    @property
    def surplus(self):
        """Pieces left over, if buying more is cheaper or the minimum is higher."""
        more = self.amount - self.need
        return format(more.normalize(), "f") if more else ""


@dataclass
class Line:
    """Everything needed of one part number for one unit."""

    kpn: str
    description: str
    quantity: Decimal
    part: Part | None = None
    offers: list = field(default_factory=list)
    choices: list = field(default_factory=list)  # best first, for the chosen quantity

    def choose(self, units, sources):
        need = self.quantity * units
        ways = [offer.best(need) for offer in self.offers if offer.source in sources]
        return sorted(ways, key=lambda way: (way.offer.expired, way.total, way.amount))

    @property
    def best(self):
        return self.choices[0] if self.choices else None

    @property
    def missing(self):
        """Why there is no price."""
        if not self.kpn:
            return "No part number"
        return "No price" if self.part else "Unknown number"


@dataclass
class Total:
    units: int
    total: Decimal
    missing: int

    @property
    def shown_total(self):
        return money(self.total)

    @property
    def shown_each(self):
        return money(self.total / self.units, 4)


@dataclass
class Cost:
    units: int
    lines: list
    totals: list
    currency: str
    no_rate: list
    sources: tuple

    @property
    def total(self):
        return next(total for total in self.totals if total.units == self.units)

    def parts_for_one(self, units):
        """The parts cost for one unit when buying for this many, and the lines without a price."""
        best = [line.choose(units, self.sources)[:1] for line in self.lines]
        total = sum((way[0].total for way in best if way), Decimal(0))
        return total / units, sum(not way for way in best)

    @property
    def expired(self):
        return sum(bool(line.best and line.best.offer.expired) for line in self.lines)


def lines_of(revisions, parts=()):
    """Everything in one unit, added up.

    Given are PCB revisions as (revision, number per unit), and parts that are not on a PCB.
    """
    lines = {}
    for revision, number in revisions:
        for entry in revision.lines.all():
            key = entry.kpn or (entry.description, revision.pk, entry.pk)
            line = lines.setdefault(key, Line(entry.kpn, entry.description, Decimal(0)))
            line.quantity += entry.quantity * number
    for use in parts:
        line = lines.setdefault(use.part.kpn, Line(use.part.kpn, "", Decimal(0)))
        line.quantity += use.quantity
    return list(lines.values())


def calculate(lines, units, *, sources=tuple(SOURCES), other_units=()):
    no_rate = _add_offers(lines)
    totals = []
    for amount in sorted({units, *other_units}):
        best = [line.choose(amount, sources)[:1] for line in lines]
        total = sum((way[0].total for way in best if way), Decimal(0))
        totals.append(Total(amount, total, sum(not way for way in best)))
    for line in lines:
        line.choices = line.choose(units, sources)
    # Lines without a price first, then the most expensive.
    lines = sorted(lines, key=lambda line: (bool(line.best), -line.best.total if line.best else 0))
    return Cost(units, lines, totals, settings.COST_CURRENCY, sorted(no_rate), sources)


def _add_offers(lines):
    """Find every current price. Returns the currencies without an exchange rate."""
    parts = {p.kpn: p for p in find_parts().filter(kpn__in=[line.kpn for line in lines])}
    links = ApprovedSource.objects.filter(
        part__in=[part.pk for part in parts.values()], state=ApprovedSource.State.APPROVED
    ).select_related("manufacturer_part__manufacturer")
    items = defaultdict(list)
    for link in links:
        items[link.part_id].append(link.manufacturer_part)
    wanted = {item.pk for found in items.values() for item in found}

    rates = exchange_rates()
    no_rate = set()
    by_part, by_item = _quoted(parts.values(), wanted, rates, no_rate)
    for item, offers in _cached(wanted, rates, no_rate).items():
        by_item[item] += offers

    for line in lines:
        line.part = parts.get(line.kpn)
        if line.part is None:
            continue
        line.description = line.part.shown_description
        line.offers = list(by_part[line.part.pk])
        for item in items[line.part.pk]:
            line.offers += [_for_item(offer, item) for offer in by_item[item.pk]]
    return no_rate


def _for_item(offer, item):
    return Offer(
        offer.source, offer.label, offer.supplier, offer.breaks, offer.quote, item, offer.expired
    )


def _quoted(parts, items, rates, no_rate):
    """Offers by part and by MPN. A supplier's newest offer replaces the earlier ones."""
    prices = (
        QuotePrice.objects.filter(quote__removed_at=None)
        .filter(Q(part__in=[part.pk for part in parts]) | Q(manufacturer_part__in=items))
        .select_related("quote")
        .order_by("-quote__quoted_on", "-quote__created_at", "quantity")
    )
    newest, breaks = {}, defaultdict(list)
    for price in prices:
        quote = price.quote
        target = (price.part_id, price.manufacturer_part_id)
        kept = newest.setdefault((target, quote.kind, quote.supplier_key), quote)
        if kept == quote:
            breaks[(target, quote)].append(price)
    by_part, by_item = defaultdict(list), defaultdict(list)
    for ((part, item), quote), found in breaks.items():
        if quote.currency not in rates:
            no_rate.add(quote.currency)
            continue
        rate = rates[quote.currency]
        offer = Offer(
            quote.kind,
            quote.short_kind,
            quote.supplier,
            tuple((Decimal(price.quantity), price.price / rate) for price in found),
            quote,
            expired=quote.expired,
        )
        (by_part[part] if part else by_item[item]).append(offer)
    return by_part, by_item


def _cached(items, rates, no_rate):
    """Distributor prices that are still in the cache. This never asks a distributor."""
    delete_expired()
    found = defaultdict(list)
    cached = CachedPrice.objects.filter(
        manufacturer_part__in=items,
        manufacturer_part__custom_made=False,
        provider__in=connected(),
    )
    for answer in cached.select_related("provider"):
        for entry in answer.offers:
            if entry["currency"] not in rates:
                no_rate.add(entry["currency"])
                continue
            try:
                breaks = tuple(
                    (Decimal(quantity), Decimal(price) / rates[entry["currency"]])
                    for quantity, price in entry["breaks"]
                )
            except InvalidOperation:
                continue
            if breaks:
                supplier = answer.provider.name
                if entry.get("seller"):
                    supplier = f"{entry['seller']} ({supplier})"
                offer = Offer(DISTRIBUTOR, "Distributor", supplier, breaks)
                found[answer.manufacturer_part_id].append(offer)
    return found
