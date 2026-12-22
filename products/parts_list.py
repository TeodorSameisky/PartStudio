"""Every part used in products, with quantities, MPNs, datasheets and prices.

Answers questions such as "all connectors in our products".
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import prefetch_related_objects

from costs.calculate import Choice, calculate, lines_of
from parts.search import find_parts
from products.models import ProductPart, ProductPcb
from products.usage import built_with
from sources.models import ApprovedSource


def plain(number):
    return format(number.normalize(), "f")


@dataclass
class UsedPart:
    part: object
    quantities: dict  # product: pieces in one of it
    items: list = field(default_factory=list)  # approved MPNs
    price: Choice | None = None

    @property
    def needed_by(self):
        return [product for product in self.quantities if not product.is_discontinued]

    @property
    def in_products(self):
        return [(product, plain(amount)) for product, amount in self.quantities.items()]


@dataclass
class PartsList:
    products: list
    units: int
    rows: list
    unknown: list  # (KPN or "", description, products): the category is not known
    no_bom: list  # products without any BOM line
    drafts: list  # (product, PCB revision) that are not released
    currency: str = ""  # empty without prices
    no_rate: list = field(default_factory=list)


def used_parts(products, *, categories=(), query="", units=100, prices=False):
    """Uses the current revision of every PCB, and parts that are not on a PCB.

    Prices are for building this many of every product, so shared parts are bought together.
    """
    products = list(products)
    uses = ProductPcb.objects.filter(product__in=products).order_by("product__name", "pcb__name")
    uses = built_with(uses)
    prefetch_related_objects([use.revision for use in uses], "lines")
    needed = defaultdict(lambda: defaultdict(Decimal))
    loose = defaultdict(list)  # lines without a KPN
    texts, drafts, with_lines = {}, [], set()
    for use in uses:
        if not use.revision.is_released:
            drafts.append((use.product, use.revision))
        for line in use.revision.lines.all():
            with_lines.add(use.product)
            if line.kpn:
                needed[line.kpn][use.product] += line.quantity * use.quantity
                texts.setdefault(line.kpn, line.description)
            else:
                loose[line].append(use.product)
    others = ProductPart.objects.filter(product__in=products).select_related("product", "part")
    for use in others:
        with_lines.add(use.product)
        needed[use.part.kpn][use.product] += use.quantity

    known = {part.kpn: part for part in find_parts().filter(kpn__in=list(needed))}
    unknown = [("", line.description, found) for line, found in loose.items()]
    unknown += [(k, texts[k], list(amounts)) for k, amounts in needed.items() if k not in known]
    wanted = {category.pk for category in categories}
    words = query.casefold().split()
    rows = []
    for part in sorted(known.values(), key=lambda part: (part.category.code, part.number)):
        text = f"{part.kpn} {part.shown_description}".casefold()
        if (not wanted or part.category_id in wanted) and all(word in text for word in words):
            rows.append(UsedPart(part, dict(needed[part.kpn])))
    _add_items(rows)
    result = PartsList(
        products, units, rows, unknown, [p for p in products if p not in with_lines], drafts
    )
    if prices:
        _add_prices(result, uses, others)
    return result


def without_mpn(result):
    """Rows that cannot be bought, because no MPN is approved, but are still needed."""
    return [row for row in result.rows if not row.items and row.needed_by]


def _add_items(rows):
    links = ApprovedSource.objects.filter(
        part__in=[row.part.pk for row in rows], state=ApprovedSource.State.APPROVED
    ).select_related("manufacturer_part__manufacturer")
    items = defaultdict(list)
    for link in links:
        items[link.part_id].append(link.manufacturer_part)
    for row in rows:
        row.items = items[row.part.pk]


def _add_prices(result, uses, others):
    shown = {row.part.kpn: row for row in result.rows}
    lines = lines_of([(use.revision, use.quantity) for use in uses], others)
    cost = calculate([line for line in lines if line.kpn in shown], result.units)
    for line in cost.lines:
        shown[line.kpn].price = line.best
    result.currency, result.no_rate = cost.currency, cost.no_rate
