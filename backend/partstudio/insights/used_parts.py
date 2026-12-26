"""Every part that goes into products, with the pieces in each product.

Answers questions such as "all connectors in our products".
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from django.db.models import Exists, OuterRef

from partstudio.domain.parts.models import Category, MpnUse, Part
from partstudio.domain.parts.queries import has_words
from partstudio.domain.pricing.cost import Choice, calculate
from partstudio.domain.products.models import (
    BomLine,
    PcbRevision,
    Product,
    ProductPart,
    ProductPcb,
)
from partstudio.domain.products.usage import InProduct, Need, current_revision
from partstudio.platform.identity.models import User
from partstudio.platform.reviews.models import State


@dataclass(frozen=True)
class UsedPart:
    """Light, because there can be many thousands. Pages load what else they show."""

    id: UUID
    kpn: str
    has_mpn: bool  # an approved one
    inside: list[InProduct]

    @property
    def needed_by(self) -> list[Product]:
        """Products that are still made."""
        return [use.product for use in self.inside if not use.product.is_discontinued]

    @property
    def pieces(self) -> Decimal:
        """For one of every product."""
        return sum((use.quantity for use in self.inside), Decimal(0))


@dataclass(frozen=True)
class UnknownPart:
    """A BOM line whose part is not in PartStudio."""

    kpn: str  # empty if the BOM names none
    description: str
    products: list[Product]


@dataclass
class UsedParts:
    products: list[Product]
    parts: list[UsedPart] = field(default_factory=list)
    unknown: list[UnknownPart] = field(default_factory=list)
    without_bom: list[Product] = field(default_factory=list)  # nothing is known about them
    drafts: list[tuple[Product, PcbRevision]] = field(default_factory=list)  # never released


def used_parts(
    products: Iterable[Product], *, categories: Sequence[Category] = (), query: str = ""
) -> UsedParts:
    """Uses the current revision of every PCB, and parts that are not on a PCB."""
    found = UsedParts(list(products))
    pieces: dict[str, dict[UUID, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    known = {product.pk: product for product in found.products}
    texts, filled = _add_boards(found, pieces)
    for use in ProductPart.objects.filter(product__in=known).select_related("part"):
        pieces[use.part.kpn][use.product_id] += use.quantity
        filled.add(use.product_id)

    approved = MpnUse.objects.filter(part=OuterRef("pk"), state=State.APPROVED)
    parts = Part.objects.filter(kpn__in=list(pieces))
    rows = list(parts.values_list("pk", "kpn", "category", Exists(approved)))
    numbers = {kpn for _, kpn, _, _ in rows}
    found.unknown += [
        UnknownPart(kpn, texts.get(kpn, ""), [known[pk] for pk in amounts])
        for kpn, amounts in pieces.items()
        if kpn not in numbers
    ]
    wanted = {category.pk for category in categories}
    if query.strip():
        matching = set(Part.objects.filter(has_words(query)).values_list("pk", flat=True))
        rows = [row for row in rows if row[0] in matching]
    found.parts = [
        UsedPart(pk, kpn, has_mpn, [InProduct(known[p], n) for p, n in pieces[kpn].items()])
        for pk, kpn, category, has_mpn in rows
        if not wanted or category in wanted
    ]
    found.without_bom = [product for product in found.products if product.pk not in filled]
    return found


def _add_boards(
    found: UsedParts, pieces: dict[str, dict[UUID, Decimal]]
) -> tuple[dict[str, str], set[UUID]]:
    """Add what is on the PCBs. Returns texts from the BOM files, and products with a BOM."""
    uses = ProductPcb.objects.filter(product__in=[product.pk for product in found.products])
    uses = uses.select_related("product", "pcb__current__pcb").order_by(
        "product__name", "pcb__name"
    )
    boards = [(use, current_revision(use.pcb)) for use in uses]
    lines: dict[UUID, list[tuple[int, str, Decimal, str]]] = defaultdict(list)
    wanted = BomLine.objects.filter(revision__in={revision.pk for _, revision in boards})
    for pk, revision_id, kpn, quantity, text in wanted.values_list(
        "pk", "revision", "kpn", "quantity", "description"
    ):
        lines[revision_id].append((pk, kpn, quantity, text))
    texts: dict[str, str] = {}
    loose: dict[int, UnknownPart] = {}
    filled = set()
    for use, revision in boards:
        if not revision.is_approved:
            found.drafts.append((use.product, revision))
        if lines[revision.pk]:
            filled.add(use.product_id)
        for pk, kpn, quantity, text in lines[revision.pk]:
            if kpn:
                pieces[kpn][use.product_id] += quantity * use.quantity
                texts.setdefault(kpn, text)
            else:
                loose.setdefault(pk, UnknownPart("", text, [])).products.append(use.product)
    found.unknown += loose.values()
    return texts, filled


@dataclass(frozen=True)
class BestPrices:
    by_kpn: dict[str, Choice | None]
    currency: str
    no_rate: list[str]  # currencies of prices that could not be used


def best_prices(user: User, parts: Iterable[UsedPart], units: int) -> BestPrices:
    """The cheapest way to buy each part for this many of every product.

    Parts that several products share are bought together.
    """
    cost = calculate(user, [Need(part.kpn, "", part.pieces) for part in parts], units)
    best = {line.need.kpn: line.best for line in cost.lines}
    return BestPrices(best, cost.currency, cost.no_rate)
