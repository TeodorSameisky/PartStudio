"""Where a KPN is used, read from the BOM of every PCB revision."""

from django.db.models import OuterRef, Subquery

from audit.history import about
from audit.models import AuditEvent
from products.models import BomLine, PcbRevision

State = PcbRevision.State


def newest_released(pcb):
    """Subquery: the id of a PCB's newest released revision."""
    released = PcbRevision.objects.filter(pcb=pcb, state=State.RELEASED)
    return Subquery(released.order_by("-released_at").values("pk")[:1])


def where_used(kpn):
    """BOM lines with this KPN, current ones first.

    Current are drafts, the newest release of a PCB, and every revision a product uses.
    """
    lines = (
        BomLine.objects.filter(kpn=kpn)
        .select_related("revision__pcb")
        .prefetch_related("revision__uses__product__family")
        .annotate(newest=newest_released(OuterRef("revision__pcb")))
        .order_by("revision__pcb__name", "-revision__created_at")
    )
    rows = []
    for line in lines:
        revision = line.revision
        line.products = [
            (use.product, format((line.quantity * use.quantity).normalize(), "f"))
            for use in sorted(revision.uses.all(), key=lambda use: use.product.name)
        ]
        line.replaced = not revision.is_draft and revision.pk != line.newest
        line.current = not line.replaced or bool(line.products)
        rows.append(line)
    return sorted(rows, key=lambda line: not line.current)


def product_history(product):
    return AuditEvent.objects.filter(about([product])).order_by("-at")


def pcb_history(pcb):
    wanted = about([pcb]) | about(list(pcb.revisions.all()))
    return AuditEvent.objects.filter(wanted).order_by("-at")
