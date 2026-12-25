"""Find products and PCBs, and what the audit log says about them."""

from collections.abc import Iterable

from django.db.models import Q, QuerySet

from partstudio.domain.products.models import Lifecycle, Pcb, Product, Tag
from partstudio.platform.audit.log import about
from partstudio.platform.audit.models import AuditEvent

CURRENT = "current"  # every lifecycle except discontinued


def find_products(
    *, query: str = "", lifecycle: str = "", tags: Iterable[str] = ()
) -> QuerySet[Product]:
    """The query is part of the name, the description or a tag. All given tags must be there."""
    products = Product.objects.prefetch_related("tags")
    if query:
        tagged = Tag.objects.filter(name__icontains=query).values("products")
        products = products.filter(
            Q(name__icontains=query) | Q(description__icontains=query) | Q(pk__in=tagged)
        )
    if lifecycle == CURRENT:
        products = products.exclude(lifecycle=Lifecycle.DISCONTINUED)
    elif lifecycle:
        products = products.filter(lifecycle=lifecycle)
    for tag in tags:
        products = products.filter(tags__name__iexact=tag)
    return products


def find_pcbs(*, query: str = "") -> QuerySet[Pcb]:
    pcbs = Pcb.objects.select_related("current")
    if query:
        pcbs = pcbs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    return pcbs


def events_of_product(product: Product) -> QuerySet[AuditEvent]:
    return AuditEvent.objects.filter(about([product]))


def events_of_pcb(pcb: Pcb) -> QuerySet[AuditEvent]:
    return AuditEvent.objects.filter(about([pcb]) | about(pcb.revisions.all()))
