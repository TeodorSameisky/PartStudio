"""Where a KPN is used, read from the BOM of every PCB revision."""

from django.db.models import F, OuterRef, Subquery

from audit.history import about
from audit.models import AuditEvent
from parts.search import find_parts
from products.models import BomLine, PcbRevision, ProductPart

State = PcbRevision.State


def newest_released(pcb):
    """Subquery: the id of a PCB's newest released revision."""
    released = PcbRevision.objects.filter(pcb=pcb, state=State.RELEASED)
    return Subquery(released.order_by("-released_at").values("pk")[:1])


def built_with(uses):
    """The PCBs of products, each with the `revision` that counts now.

    That is the newest release, or the latest draft of a PCB that was never released.
    """
    uses = list(uses.select_related("product", "pcb"))
    revisions = PcbRevision.objects.filter(
        pcb__in={use.pcb_id for use in uses}, state__in=PcbRevision.KEPT
    )
    released = F("released_at").desc(nulls_last=True)
    current = {}
    for revision in revisions.select_related("pcb").order_by(released, "-created_at"):
        current.setdefault(revision.pcb_id, revision)
    for use in uses:
        use.revision = current[use.pcb_id]
    return uses


def with_parts(uses):
    """Parts that products contain without a PCB, with what find_parts knows about them."""
    uses = list(uses.select_related("product"))
    parts = find_parts().in_bulk({use.part_id for use in uses})
    for use in uses:
        use.part = parts[use.part_id]
    return uses


def directly_in(kpn):
    """(product, quantity) for products that contain this part without a PCB."""
    uses = ProductPart.objects.filter(part__kpn=kpn).select_related("product")
    return [(use.product, use.amount) for use in uses.order_by("product__name")]


def where_used(kpn):
    """BOM lines with this KPN, current ones first.

    Current are drafts and the newest release of a PCB. They name every product with that PCB.
    """
    lines = (
        BomLine.objects.filter(kpn=kpn, revision__state__in=PcbRevision.KEPT)
        .select_related("revision__pcb")
        .prefetch_related("revision__pcb__uses__product")
        .annotate(newest=newest_released(OuterRef("revision__pcb")))
        .order_by("revision__pcb__name", "-revision__created_at")
    )
    rows = []
    for line in lines:
        revision = line.revision
        line.current = not (revision.is_released and revision.pk != line.newest)
        uses = revision.pcb.uses.all() if line.current else []
        line.products = [
            (use.product, format((line.quantity * use.quantity).normalize(), "f"))
            for use in sorted(uses, key=lambda use: use.product.name)
        ]
        rows.append(line)
    return sorted(rows, key=lambda line: not line.current)


def usage(kpn, *, hide_discontinued=False):
    """Where a part is used, for a page. Discontinued products can be left out.

    A PCB is left out with them if only discontinued products have it.
    """
    lines, direct = where_used(kpn), directly_in(kpn)
    products = {use.product for line in lines for use in line.revision.pcb.uses.all()}
    products |= {product for product, _ in direct}
    if hide_discontinued:
        lines = [line for line in lines if _still_made(line.revision.pcb)]
        for line in lines:
            line.products = _without_discontinued(line.products)
        direct = _without_discontinued(direct)
    return {
        "used": lines,
        "direct": direct,
        "discontinued": sum(product.is_discontinued for product in products),
        "hiding": hide_discontinued,
    }


def _still_made(pcb):
    """Also true for a PCB that no product has yet."""
    uses = pcb.uses.all()
    return not uses or any(not use.product.is_discontinued for use in uses)


def _without_discontinued(rows):
    return [(product, amount) for product, amount in rows if not product.is_discontinued]


def product_history(product):
    return AuditEvent.objects.filter(about([product])).order_by("-at")


def pcb_history(pcb):
    wanted = about([pcb]) | about(list(pcb.revisions.all()))
    return AuditEvent.objects.filter(wanted).order_by("-at")
