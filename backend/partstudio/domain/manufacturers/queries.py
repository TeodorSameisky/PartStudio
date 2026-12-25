"""Find MPNs and manufacturers."""

from django.db.models import Q, QuerySet

from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.manufacturers.mpns import check_due
from partstudio.platform.audit.log import about
from partstudio.platform.reviews.models import State


def find_mpns(
    *,
    query: str = "",
    state: str = "",
    status: str = "",
    rohs: str = "",
    custom_made: bool | None = None,
    due: bool = False,
) -> QuerySet[ManufacturerPart]:
    """The query is part of the MPN, its description or any name of the manufacturer.

    Discarded MPNs only appear when they are asked for.
    """
    items = ManufacturerPart.objects.select_related("manufacturer")
    items = items.filter(state=state) if state else items.exclude(state=State.DISCARDED)
    if query:
        found = Q(description__icontains=query) | Q(manufacturer__names__name__icontains=query)
        if key := match_key(query):
            found |= Q(key__contains=key)
        items = items.filter(pk__in=ManufacturerPart.objects.filter(found).values("pk"))
    if status:
        items = items.filter(status=status)
    if rohs:
        items = items.filter(rohs=rohs)
    if custom_made is not None:
        items = items.filter(custom_made=custom_made)
    if due:
        items = check_due(items)
    return items.order_by("mpn", "manufacturer__name", "pk")


def manufacturer_events(item: ManufacturerPart) -> Q:
    """Changes to the manufacturer since this MPN exists."""
    return about([item.manufacturer]) & Q(
        action__in=["manufacturer.changed", "manufacturer.merged"], at__gte=item.created_at
    )
