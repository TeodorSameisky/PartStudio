"""Prepares events for the log pages: their day and a link to the item."""

from datetime import timedelta

from django.apps import apps
from django.db.models import prefetch_related_objects
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from accounts.privileges import Privilege

# Item: (page, the field that the page's address needs, who may open the page)
PAGES = {
    "parts.part": ("part_detail", "kpn", Privilege.PART_VIEW),
    "parts.partrevision": ("part_detail", "part__kpn", Privilege.PART_VIEW),
    "sources.approvedsource": ("part_detail", "part__kpn", Privilege.PART_VIEW),
    "sources.manufacturerpart": ("mpn_detail", "pk", Privilege.PART_VIEW),
    "parts.category": ("category_detail", "code", Privilege.PART_VIEW),
    "parts.parameter": ("category_detail", "category__code", Privilege.PART_VIEW),
    "parts.numberreservation": ("category_detail", "category__code", Privilege.PART_VIEW),
    "products.product": ("product_detail", "pk", Privilege.PRODUCT_VIEW),
    "products.pcb": ("pcb_detail", "pk", Privilege.PRODUCT_VIEW),
    "products.pcbrevision": ("pcb_revision", "pk", Privilege.PRODUCT_VIEW),
    "costs.quote": ("quote_detail", "pk", Privilege.COST_VIEW),
    "costs.purchase": ("pcb_cost", "revision", Privilege.COST_VIEW),
    "products.family": ("family_edit", "pk", Privilege.PRODUCT_EDIT),
    "sources.manufacturer": ("manufacturer_edit", "pk", Privilege.SOURCE_DRAFT),
    "prices.provider": ("provider_edit", "code", Privilege.PRICE_MANAGE),
    "accounts.user": ("user_edit", "pk", Privilege.USER_MANAGE),
    "accounts.role": ("role_edit", "pk", Privilege.USER_MANAGE),
}


def present(events, user):
    """Give each event its day, and a link if the item still exists and the user may open it."""
    events = list(events)
    prefetch_related_objects(events, "actor")
    links = _links(events, user)
    today = timezone.localdate()
    for event in events:
        event.link = links.get((event.entity_type, event.entity_id))
        day = timezone.localtime(event.at).date()
        names = {today: "Today", today - timedelta(days=1): "Yesterday"}
        event.day = names.get(day, f"{day:%A}, {day.isoformat()}")
    return events


def _links(events, user):
    links = {}
    for kind, (page, field, privilege) in PAGES.items():
        ids = {event.entity_id for event in events if event.entity_type == kind}
        if not ids or privilege not in user.privileges:
            continue
        found = apps.get_model(kind).objects.filter(pk__in=ids).values_list("pk", field)
        for pk, value in found:
            try:
                links[kind, str(pk)] = reverse(page, args=[value])
            except NoReverseMatch:  # the item stays in the log without a link
                continue
    return links
