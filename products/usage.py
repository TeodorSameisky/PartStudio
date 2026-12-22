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
    revisions = PcbRevision.objects.filter(pcb__in={use.pcb_id for use in uses})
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
        BomLine.objects.filter(kpn=kpn)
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


def product_history(product):
    return AuditEvent.objects.filter(about([product])).order_by("-at")


def pcb_history(pcb):
    wanted = about([pcb]) | about(list(pcb.revisions.all()))
    return AuditEvent.objects.filter(wanted).order_by("-at")
