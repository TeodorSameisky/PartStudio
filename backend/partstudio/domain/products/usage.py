"""Where a part is used, and what one unit of a product or PCB needs."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from partstudio.core.errors import never
from partstudio.domain.products.models import (
    BomLine,
    Pcb,
    PcbRevision,
    Product,
    ProductPart,
    ProductPcb,
)
from partstudio.domain.products.pcbs import KEPT

# --- What one unit needs ---------------------------------------------------


@dataclass(frozen=True)
class Board:
    """The revision of a PCB that is built now, and how many go into one unit."""

    revision: PcbRevision
    quantity: int = 1


@dataclass(frozen=True)
class Place:
    """Where a BOM names something."""

    revision: PcbRevision
    references: str


@dataclass
class Need:
    """Everything needed of one part number for one unit."""

    kpn: str  # empty if the BOM names none
    description: str  # as in the BOM file
    quantity: Decimal
    places: list[Place] = field(default_factory=list)


def current_revision(pcb: Pcb) -> PcbRevision:
    """Only for PCBs of products, which always have one."""
    return pcb.current or never(f"{pcb} is in a product but has no revision")


def boards_of(product: Product) -> list[Board]:
    uses = product.pcbs.select_related("pcb__current__pcb")
    return [Board(current_revision(use.pcb), use.quantity) for use in uses]


def needs_of(boards: Iterable[Board], parts: Iterable[ProductPart] = ()) -> list[Need]:
    """The BOMs of these boards added up, with parts that are not on a PCB."""
    boards = list(boards)
    lines: dict[object, list[BomLine]] = {}
    for line in BomLine.objects.filter(revision__in={board.revision.pk for board in boards}):
        lines.setdefault(line.revision_id, []).append(line)
    found: dict[object, Need] = {}
    for board in boards:
        for line in lines.get(board.revision.pk, []):
            # Lines without a number stay apart, because nobody knows whether they are the same.
            need = found.setdefault(
                line.kpn or line.pk, Need(line.kpn, line.description, Decimal(0))
            )
            need.quantity += line.quantity * board.quantity
            need.places.append(Place(board.revision, line.designators))
    for use in parts:
        need = found.setdefault(use.part.kpn, Need(use.part.kpn, "", Decimal(0)))
        need.quantity += use.quantity
    return list(found.values())


def product_needs(product: Product) -> list[Need]:
    return needs_of(boards_of(product), product.parts.select_related("part"))


# --- Where a part is used --------------------------------------------------


@dataclass(frozen=True)
class InProduct:
    product: Product
    quantity: Decimal  # pieces in one product


@dataclass(frozen=True)
class OnPcb:
    """A BOM line with the part."""

    revision: PcbRevision
    quantity: Decimal
    designators: str
    replaced: bool  # there is a newer release, so no product is built with it any more
    products: list[InProduct] = field(default_factory=list)


@dataclass(frozen=True)
class Usage:
    on_pcbs: list[OnPcb]  # what is built now comes first
    directly: list[InProduct]  # without a PCB
    # How many there are, whether they are listed or not.
    replaced: int  # revisions
    discontinued: int  # products


def where_used(kpn: str, *, replaced: bool = True, discontinued: bool = True) -> Usage:
    """BOM lines and products with this part.

    What is no longer current can be left out: replaced revisions, and discontinued products
    with the PCBs that only they have.
    """
    lines = BomLine.objects.filter(kpn=kpn, revision__state__in=KEPT)
    lines = lines.select_related("revision__pcb").order_by(
        "revision__pcb__name", "-revision__created_at"
    )
    by_pcb: dict[object, list[ProductPcb]] = {}
    pcbs = {line.revision.pcb_id for line in lines}
    uses = ProductPcb.objects.filter(pcb__in=pcbs).select_related("product")
    for pcb_use in uses.order_by("product__name"):
        by_pcb.setdefault(pcb_use.pcb_id, []).append(pcb_use)
    direct = ProductPart.objects.filter(part__kpn=kpn).select_related("product")
    directly = [InProduct(use.product, use.quantity) for use in direct.order_by("product__name")]

    on_pcbs = []
    for line in lines:
        inside = [
            InProduct(use.product, line.quantity * use.quantity)
            for use in by_pcb.get(line.revision.pcb_id, [])
        ]
        listed = [row for row in inside if discontinued or not row.product.is_discontinued]
        is_old = line.revision.is_replaced
        if (is_old and not replaced) or (inside and not listed):
            continue
        on_pcbs.append(
            OnPcb(
                revision=line.revision,
                quantity=line.quantity,
                designators=line.designators,
                replaced=is_old,
                products=[] if is_old else listed,
            )
        )
    products = {use.product for found in by_pcb.values() for use in found}
    products |= {row.product for row in directly}
    return Usage(
        on_pcbs=sorted(on_pcbs, key=lambda row: row.replaced),
        directly=[row for row in directly if discontinued or not row.product.is_discontinued],
        replaced=sum(line.revision.is_replaced for line in lines),
        discontinued=sum(product.is_discontinued for product in products),
    )
