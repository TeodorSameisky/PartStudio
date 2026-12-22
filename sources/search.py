"""Search MPNs, for the list page and for AI clients."""

from collections import defaultdict

from django.db.models import Q

from sources.models import ApprovedSource, ManufacturerPart, match_key


def find_mpns(*, query="", status="", rohs="", custom_made=None, discarded=False):
    """The query is part of the MPN, its description or any name of the manufacturer."""
    items = ManufacturerPart.objects.select_related("manufacturer")
    put_away = Q(state=ManufacturerPart.State.DISCARDED)
    items = items.filter(put_away if discarded else ~put_away)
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
    return items.order_by("mpn", "manufacturer__name")


def waiting_mpns(parts):
    """The MPNs proposed for each of these parts: {part id: MPNs}."""
    found = defaultdict(list)
    for use in ApprovedSource.objects.filter(
        part__in=parts, state=ApprovedSource.State.PROPOSED
    ).select_related("manufacturer_part__manufacturer"):
        found[use.part_id].append(use.manufacturer_part)
    return found
