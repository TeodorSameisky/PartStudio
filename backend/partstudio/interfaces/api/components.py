"""What the page in KiCad's panel “Remote Symbols” shows and places in the schematic.

These are the approved parts that KiCad's HTTP library has too. The page itself is in
`frontend/src/panel`, and the sign-in in `interfaces/eda/kicad/panel.py`.
"""

import base64
import json
from collections.abc import Sequence

from django.conf import settings
from ninja import Query, Router
from pydantic import BaseModel

from partstudio.core.errors import Missing
from partstudio.domain.cad.catalogue import Entry, entries, find_offered
from partstudio.domain.cad.components import Component, component_of, is_installed
from partstudio.domain.parts.models import MpnUse, Part
from partstudio.interfaces import links
from partstudio.interfaces.api.auth import IN_KICAD, Request
from partstudio.interfaces.api.cad import ItemVersionInfo, version_infos
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

router = Router(tags=["KiCad's panel"], auth=IN_KICAD)


class ComponentRow(BaseModel):
    kpn: str
    value: str
    description: str


class ComponentQuery(PageQuery):
    q: str = ""  # number, description or MPN
    category: str = ""  # its code


def _rows(parts: Sequence[Part]) -> list[ComponentRow]:
    return [
        ComponentRow(kpn=entry.part.kpn, value=entry.value, description=entry.description)
        for entry in entries(parts)
    ]


@router.get("/kicad/components", response=Page[ComponentRow])
def list_components(request: Request, query: Query[ComponentQuery]) -> Page[ComponentRow]:
    """Approved parts with approved CAD data, without those that are marked “do not use”."""
    require(request.user, Privilege.PART_VIEW)
    return page_of_rows(find_offered(query.q, query.category), query, _rows)


class NamedValue(BaseModel):
    name: str
    value: str


class ComponentMpn(BaseModel):
    manufacturer: str
    mpn: str


class ComponentDetail(BaseModel):
    kpn: str
    category: str  # its name
    value: str
    description: str
    symbol: ItemVersionInfo
    footprint: ItemVersionInfo | None
    pads: dict[str, list[str]]  # of the pins whose pads have other numbers
    footprint_installed: bool  # otherwise it is copied into the project
    values: list[NamedValue]
    mpns: list[ComponentMpn]


def _entry(kpn: str) -> Entry:
    found = entries(find_offered().filter(kpn=kpn))
    if not found:
        raise Missing(f"{kpn} is not in the library any more.")
    return found[0]


@router.get("/kicad/components/{number:kpn}", response=ComponentDetail)
def get_component(request: Request, kpn: str) -> ComponentDetail:
    require(request.user, Privilege.PART_VIEW)
    entry = _entry(kpn)
    symbol, footprint = entry.symbol, entry.footprint
    infos = version_infos(version for version in (symbol, footprint) if version)
    uses = MpnUse.objects.filter(part=entry.part, state=State.APPROVED)
    mpns = uses.values_list("manufacturer_part__manufacturer__name", "manufacturer_part__mpn")
    return ComponentDetail(
        kpn=entry.part.kpn,
        category=entry.part.category.name,
        value=entry.value,
        description=entry.description,
        symbol=infos[symbol.pk],
        footprint=infos[footprint.pk] if footprint else None,
        pads=symbol.facts["pads"].get(footprint.item.name, {}) if footprint else {},
        footprint_installed=footprint is not None and is_installed(footprint, request.user),
        values=[NamedValue(name=name, value=value) for name, value in entry.parameters],
        mpns=[ComponentMpn(manufacturer=maker, mpn=mpn) for maker, mpn in mpns],
    )


class ComponentFiles(BaseModel):
    """What KiCad needs to place it. The page hands both over as they are."""

    library: str  # in the project, behind a prefix of KiCad
    data: str


@router.get("/kicad/components/{number:kpn}/files", response=ComponentFiles)
def get_component_files(request: Request, kpn: str) -> ComponentFiles:
    for privilege in (Privilege.PART_VIEW, Privilege.CAD_DOWNLOAD):
        require(request.user, privilege)
    link = settings.BASE_URL + links.part(kpn)
    component = component_of(_entry(kpn), link, request.user)
    return ComponentFiles(library="partstudio", data=_as_kicad_reads(component))


def _as_kicad_reads(component: Component) -> str:
    """A list of files in the format of the command PLACE_COMPONENT."""
    pieces = {"symbol": component.symbol, "footprint": component.footprint}
    files = [
        {
            "type": kind,
            "name": piece.name,
            "content": base64.b64encode(piece.content).decode(),
            "compression": "NONE",
        }
        for kind, piece in pieces.items()
        if piece
    ]
    return base64.b64encode(json.dumps(files).encode()).decode()
