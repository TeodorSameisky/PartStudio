"""Every part used in products, with quantities, MPNs, datasheets and prices.

Answers questions such as "all connectors in our products".
"""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Exists, OuterRef

from costs.calculate import Choice, Line, calculate
from parts.models import Part
from parts.search import find_parts
from products.models import BomLine, ProductPart, ProductPcb
from products.usage import built_with
from sources.models import ApprovedSource


def plain(number):
    return format(number.normalize(), "f")


@dataclass
class UsedPart:
    """Light, because there can be many thousands. `add_details` fills the rest."""

    pk: object
    kpn: str
    has_mpn: bool  # an approved one
    quantities: list  # (product, pieces in one of it)
    part: object = None
    items: list = field(default_factory=list)  # approved MPNs
    price: Choice | None = None

    @property
    def needed_by(self):
        return [product for product, _ in self.quantities if not product.is_discontinued]

    @property
    def in_products(self):
        return [(product, plain(amount)) for product, amount in self.quantities]


@dataclass
class PartsList:
    products: list
    rows: list
    unknown: list  # (KPN or "", description, products): the category is not known
    no_bom: list  # products without any BOM line
    drafts: list  # (product, PCB revision) that are not released


def used_parts(products, *, categories=(), query=""):
    """Uses the current revision of every PCB, and parts that are not on a PCB."""
    products = list(products)
    uses = ProductPcb.objects.filter(product__in=products).order_by("product__name", "pcb__name")
    uses = built_with(uses)
    lines = defaultdict(list)
    found = BomLine.objects.filter(revision__in={use.revision.pk for use in uses})
    for revision, *line in found.values_list("revision", "pk", "kpn", "quantity", "description"):
        lines[revision].append(line)
    needed = defaultdict(dict)  # KPN: {product id: [product, pieces]}
    loose = {}  # lines without a KPN
    texts, drafts, with_lines = {}, [], set()
    for use in uses:
        product = use.product
        if not use.revision.is_released:
            drafts.append((product, use.revision))
        if lines[use.revision.pk]:
            with_lines.add(product)
        for pk, kpn, quantity, text in lines[use.revision.pk]:
            if kpn:
                entry = needed[kpn].setdefault(use.product_id, [product, Decimal(0)])
                entry[1] += quantity * use.quantity
                texts.setdefault(kpn, text)
            else:
                loose.setdefault(pk, (text, []))[1].append(product)
    others = ProductPart.objects.filter(product__in=products).select_related("product", "part")
    for use in others:
        with_lines.add(use.product)
        entry = needed[use.part.kpn].setdefault(use.product_id, [use.product, Decimal(0)])
        entry[1] += use.quantity

    approved = ApprovedSource.objects.filter(
        part=OuterRef("pk"), state=ApprovedSource.State.APPROVED
    )
    parts = Part.objects.filter(kpn__in=list(needed)).order_by("category__code", "number")
    parts = list(parts.values_list("pk", "kpn", "category", Exists(approved)))
    known = {kpn for _, kpn, _, _ in parts}
    unknown = [("", text, found) for text, found in loose.values()]
    unknown += [
        (k, texts[k], [product for product, _ in amounts.values()])
        for k, amounts in needed.items()
        if k not in known
    ]
    if categories:
        wanted = {category.pk for category in categories}
        parts = [part for part in parts if part[2] in wanted]
    for word in query.split():
        matching = set(find_parts(query=word).values_list("pk", flat=True))
        parts = [part for part in parts if part[0] in matching]
    rows = [UsedPart(pk, kpn, has_mpn, list(needed[kpn].values())) for pk, kpn, _, has_mpn in parts]
    empty = [product for product in products if product not in with_lines]
    return PartsList(products, rows, unknown, empty, drafts)


def without_mpn(result):
    """Rows that cannot be bought, because no MPN is approved, but are still needed."""
    return [row for row in result.rows if not row.has_mpn and row.needed_by]


def add_details(rows):
    """Give the rows of one page their part and approved MPNs."""
    parts = find_parts().in_bulk([row.pk for row in rows])
    links = ApprovedSource.objects.filter(
        part__in=list(parts), state=ApprovedSource.State.APPROVED
    ).select_related("manufacturer_part__manufacturer")
    items = defaultdict(list)
    for link in links:
        items[link.part_id].append(link.manufacturer_part)
    for row in rows:
        row.part, row.items = parts[row.pk], items[row.pk]


def add_prices(rows, units):
    """Give the rows of one page their best price. Returns the currency, and those without a rate.

    It is for building this many of every product, so shared parts are bought together.
    """
    lines = [Line(row.kpn, "", sum((n for _, n in row.quantities), Decimal(0))) for row in rows]
    cost = calculate(lines, units)
    best = {line.kpn: line.best for line in cost.lines}
    for row in rows:
        row.price = best[row.kpn]
    return cost.currency, cost.no_rate
