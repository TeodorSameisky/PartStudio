"""Helpers for pages that show the history of a record."""

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

LATEST = 10  # shown on the page of the record itself


def about(objects):
    """Events about these objects of one kind."""
    if not objects:
        return Q(pk__in=[])
    kind = objects[0]._meta.label_lower
    return Q(entity_type=kind, entity_id__in=[str(item.pk) for item in objects])


def history_page(request, events, title, back):
    page = Paginator(events, 50).get_page(request.GET.get("page"))
    context = {"page": page, "title": title, "back": back}
    return render(request, "audit/history.html", context)
