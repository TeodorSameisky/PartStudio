"""KiCad's HTTP library: all parts with their fields.

KiCad reads every category when it starts, and again every few minutes in the background. It
draws a part with a symbol from the package that is installed on the computer.
"""

from functools import partial
from typing import Any
from uuid import UUID

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.gzip import gzip_page

from partstudio.domain.cad.catalogue import Entry, entries, offered
from partstudio.domain.cad.kicad.package import LIBRARY, NICKNAME
from partstudio.domain.parts.models import Category
from partstudio.interfaces import links
from partstudio.interfaces.eda.kicad.access import opened_by_key

# Such parts stay in KiCad, because designs that have them would otherwise lose their data.
OLD = {"id": "do-not-use", "name": "Do not use"}
REFRESH = 600  # seconds


@partial(opened_by_key, is_use=False)  # people save it with their browser
def settings_file(request: HttpRequest, key: str) -> HttpResponse:
    """For KiCad's list of symbol libraries. KiCad calls the library like the file."""
    source = {
        "type": "REST_API",
        "api_version": "v1",
        "root_url": settings.BASE_URL + reverse("kicad-library").removesuffix("/v1/"),
        "token": key,
        "timeout_parts_seconds": REFRESH,
        "timeout_categories_seconds": REFRESH,
    }
    content = {
        "meta": {"version": 1.0},
        "name": LIBRARY,
        "description": "Approved parts",
        "source": source,
    }
    answer = JsonResponse(content, json_dumps_params={"indent": 2})
    answer["Content-Disposition"] = f'attachment; filename="{LIBRARY}.kicad_httplib"'
    return answer


@opened_by_key
def start(request: HttpRequest) -> HttpResponse:
    """KiCad only looks whether it understands the answer."""
    return JsonResponse({"categories": "", "parts": ""})


@opened_by_key
def categories(request: HttpRequest) -> HttpResponse:
    """Those with parts. KiCad asks only when it starts, so a new one appears after a restart."""
    parts = offered()
    used = Category.objects.filter(pk__in=parts.filter(do_not_use=False).values("category"))
    found = [{"id": one.code, "name": str(one), "description": one.description} for one in used]
    if parts.filter(do_not_use=True).exists():
        found.append(OLD)
    return JsonResponse(found, safe=False)


@opened_by_key
@gzip_page
def parts_of_category(request: HttpRequest, category: str) -> HttpResponse:
    parts = offered().order_by("kpn_order", "kpn")
    if category == OLD["id"]:
        parts = parts.filter(do_not_use=True)
    else:
        parts = parts.filter(category__code=category, do_not_use=False)
    return JsonResponse([_part(entry) for entry in entries(parts)], safe=False)


@opened_by_key
def part(request: HttpRequest, part_id: UUID) -> HttpResponse:
    found = entries(offered().filter(pk=part_id))
    if not found:
        raise Http404
    return JsonResponse(_part(found[0]))


def _part(entry: Entry) -> dict[str, Any]:
    kpn, symbol, footprint = entry.part.kpn, entry.symbol, entry.footprint
    return {
        "id": str(entry.part.pk),
        "name": kpn,
        "description": entry.description,
        "keywords": " ".join(entry.mpns),
        "symbolIdStr": f"{NICKNAME}:{symbol.item.name}",
        "exclude_from_bom": "False",
        "exclude_from_board": str(footprint is None),
        "exclude_from_sim": str(bool(symbol.facts.get("exclude_from_sim"))),
        "fields": {
            "reference": _field(symbol.facts["reference"], visible=True),
            "value": _field(entry.value, visible=True),
            "footprint": _field(f"{NICKNAME}:{footprint.item.name}" if footprint else ""),
            "datasheet": _field(settings.BASE_URL + links.part(kpn)),
            "description": _field(entry.description),
            **{name: _field(text) for name, text in entry.fields.items()},
        },
    }


def _field(text: str, *, visible: bool = False) -> dict[str, str]:
    return {"value": text, "visible": str(visible)}
