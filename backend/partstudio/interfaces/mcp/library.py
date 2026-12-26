"""Tools about symbols and footprints, and what answers about parts say of them."""

from collections.abc import Iterable
from typing import Any

from pydantic import Field

from partstudio.core.errors import Missing
from partstudio.domain.cad.catalogue import Entry, entries
from partstudio.domain.cad.checks import check_convention, check_pair
from partstudio.domain.cad.comparison import differences
from partstudio.domain.cad.contents import text_of
from partstudio.domain.cad.fitting import newest, pairs_of
from partstudio.domain.cad.kicad.footprints import footprint_in
from partstudio.domain.cad.kicad.klc import Finding
from partstudio.domain.cad.kicad.package import NICKNAME
from partstudio.domain.cad.kicad.pads import Pad, pads_of
from partstudio.domain.cad.kicad.sexpr import parse
from partstudio.domain.cad.models import Assignment, CadRevision, ItemKind, ItemVersion, LibraryItem
from partstudio.domain.cad.queries import (
    contents_of,
    find_items,
    parts_using,
    versions_before,
    versions_of,
    versions_shown,
)
from partstudio.domain.cad.revisions import approved_cad, count_parts, open_cad
from partstudio.domain.parts.models import Part
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import address, edit_version
from partstudio.interfaces.mcp.registry import Facts, Paged, Text, page, tool
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

MOST_NAMED = 50  # parts and findings; the page has all of them


# --- One symbol or footprint -----------------------------------------------


def drawing_facts(kind: str, facts: dict[str, Any]) -> Facts:
    """What can be read from its file."""
    shared = {"description": facts["description"], "keywords": facts["keywords"]}
    if kind == ItemKind.SYMBOL:
        return {
            **shared,
            "reference": facts["reference"],
            "pins": len(facts["pins"]),
            "units": facts["units"],
        }
    models = facts["models"]
    return {
        **shared,
        "pads": len(facts["pads"]),
        "smd_pads": facts["smd"],
        "through_hole_pads": facts["through_hole"],
        "pitch_mm": facts["pitch"],
        "courtyard_mm": facts["size"],
        "model_3d": models[0]["name"] if models else None,
    }


def _item_facts(version: ItemVersion, parts: int) -> Facts:
    item = version.item
    return {
        "kind": item.kind,
        "name": item.name,
        "state": State(version.revision.state).label,
        "version": version.number,
        **drawing_facts(item.kind, version.facts),
        "used_by_parts": parts,
        "page": address(links.library_item(item.pk)),
    }


def convention_facts(findings: Iterable[Finding]) -> list[Facts]:
    """What the KiCad Library Convention says. It only advises."""
    return [
        {
            "rule": finding.rule,
            "text": finding.text,
            "must": finding.must,
            "pins_or_pads": list(finding.numbers),
        }
        for finding in list(findings)[:MOST_NAMED]
    ]


class SearchLibrary(Paged):
    query: Text = Field(
        "", description="Words of the name, the description or the keywords, such as SOIC 8."
    )
    kind: ItemKind | None = Field(None, description="Only symbols, or only footprints.")
    unused: bool = Field(False, description="Only those that no approved part uses.")


@tool("Search the library", Privilege.PART_VIEW)
def search_library(user: User, wanted: SearchLibrary) -> Facts:
    """Search the symbols and footprints that parts can use in KiCad.

    Use the exact name for choose_cad_data. A draft or something in review can already be chosen,
    but is not in KiCad before its approval.
    """

    def show(rows: list[LibraryItem]) -> list[Facts]:
        used = count_parts(rows)
        found = ItemVersion.objects.filter(pk__in=[item.shown_id for item in rows])
        versions = found.select_related("item", "revision").in_bulk()
        return [_item_facts(versions[item.shown_id], used[item.pk]) for item in rows]

    found = find_items(query=wanted.query, kind=wanted.kind or "", unused=wanted.unused)
    return page(found, wanted, show)


def find_item(kind: ItemKind, name: str) -> LibraryItem:
    item = find_items(kind=kind).filter(name__iexact=name.strip()).first()
    if item is None:
        raise Missing(f"There is no {kind} “{name}” in the library. Call search_library.")
    return item


class GetLibraryItem(Paged):
    kind: ItemKind
    name: Text = Field(description="For example R_0603_1608Metric.")
    limit: int = Field(200, ge=1, le=1000, description="Most pins or pads to return.")


@tool("Get a symbol or footprint", Privilege.PART_VIEW)
def get_library_item(user: User, wanted: GetLibraryItem) -> Facts:
    """Everything about one symbol or footprint: its pins or pads (rows), sizes, 3D model, the
    parts that use it, and what the KiCad Library Convention says about the drawing.

    Pins or pads can be compared with a datasheet. Pads are in mm from the origin, x to the right
    and y down, before they are turned by "angle". "newer_version" waits for its approval.
    """
    item = find_item(wanted.kind, wanted.name)
    shown = ItemVersion.objects.select_related("item", "revision", "file").get(pk=item.shown_id)
    versions = versions_of(item).filter(number__gt=shown.number)
    newer = next((one for one in versions if one.revision.is_open), None)
    parts = parts_using(item).order_by("kpn_order", "kpn")
    if item.kind == ItemKind.SYMBOL:
        rows = page(shown.facts["pins"], wanted, _pins)
    else:
        rows = page(_real_pads(shown), wanted, _pads)
    return {
        **_item_facts(shown, parts.count()),
        "parts": list(parts.values_list("kpn", flat=True)[:MOST_NAMED]),
        "convention": convention_facts(check_convention(shown)),
        "newer_version": {
            "version": newer.number,
            "state": State(newer.revision.state).label,
            "change": str(newer.revision),
            "differences": differences(shown.facts, newer.facts),
        }
        if newer
        else None,
        **rows,
    }


def _pins(rows: list[Facts]) -> list[Facts]:
    return [
        {"number": pin["number"], "name": pin["name"], "type": pin["type"], "unit": pin["unit"]}
        for pin in rows
    ]


def _real_pads(version: ItemVersion) -> list[Pad]:
    """Without mere openings for solder paste."""
    pads = pads_of(footprint_in(parse(text_of(version))))
    return [pad for pad in pads if pad.is_copper or pad.has_hole]


def _pads(rows: list[Pad]) -> list[Facts]:
    return [
        {
            "number": pad.number,
            "type": pad.kind,
            "shape": pad.shape,
            "x": pad.at[0],
            "y": pad.at[1],
            "width": pad.size[0],
            "height": pad.size[1],
            "angle": pad.angle,
            "hole": list(pad.hole_size) if pad.has_hole else None,
        }
        for pad in rows
    ]


# --- What a part has -------------------------------------------------------


def cad_version(part: Part) -> tuple[str, int | None]:
    """The `edit_version` of its CAD data, and the version of the draft if there is one."""
    if opened := open_cad(part):
        return edit_version(opened), opened.version
    known = approved_cad(part)
    return edit_version(known.revision) if known else "none", None


def cad_facts(user: User, part: Part) -> Facts:
    """What schematic and board use for a part: now, and after a change that is still open."""
    known, opened = approved_cad(part), open_cad(part)
    in_kicad = entries([part]) if part.current_id else []
    facts: Facts = {
        "approved": _chosen(known, newest(_ids(known))) if known else None,
        "open_change": _open_change(opened) if opened else None,
        "in_kicad": _in_kicad(in_kicad[0]) if in_kicad else None,
    }
    if user.may(Privilege.CAD_EDIT):
        facts["edit_version"] = cad_version(part)[0]
    return facts


def _ids(assignment: Assignment) -> list[Any]:
    return [pk for pk in (assignment.symbol_id, assignment.footprint_id) if pk]


def _chosen(assignment: Assignment, versions: dict[Any, ItemVersion]) -> Facts:
    symbol = versions.get(assignment.symbol_id) if assignment.symbol_id else None
    footprint = versions.get(assignment.footprint_id) if assignment.footprint_id else None
    name = footprint.item.name if footprint else ""
    found = check_pair(
        symbol.facts if symbol else None, footprint.facts if footprint else None, name
    )
    return {
        "symbol": symbol.item.name if symbol else None,
        "footprint": name or None,
        "value": assignment.value or "automatic",
        "has_3d_model": bool(footprint and footprint.facts["models"]),
        "errors": list(found.errors),
        "notes": list(found.notes),
    }


def _open_change(revision: CadRevision) -> Facts:
    assignment = revision.assignments.get()
    own = [assignment.symbol_id, assignment.footprint_id]
    pairs = pairs_of(revision)
    others = [
        pair
        for pair in pairs
        if [side and side.item_id for side in (pair.symbol, pair.footprint)] != own
    ]
    return {
        "state": State(revision.state).label,
        "reason": revision.change_reason,
        **_chosen(assignment, versions_shown(revision, _ids(assignment))),
        "new_in_the_library": new_versions(revision),
        "other_parts_that_change": sum(pair.parts for pair in pairs) - 1,
        "errors_of_other_parts": [
            f"{pair}: {error}" for pair in others for error in pair.findings.errors
        ],
    }


def new_versions(revision: CadRevision) -> list[Facts]:
    """What a change brings into the library."""
    before = versions_before(revision)
    return [
        {
            "what": f"{version.item.get_kind_display()} {version.item.name}",
            "new_in_the_library": version.item_id not in before,
            "differences": differences(before[version.item_id].facts, version.facts)
            if version.item_id in before
            else [],
        }
        for version in contents_of(revision)
    ]


def _in_kicad(entry: Entry) -> Facts:
    """Exactly what KiCad gets from PartStudio's library, for whoever draws a schematic."""
    footprint = entry.footprint
    return {
        "symbol": f"{NICKNAME}:{entry.symbol.item.name}",
        "footprint": f"{NICKNAME}:{footprint.item.name}" if footprint else None,
        "value": entry.value,
        "datasheet": address(links.part(entry.part.kpn)),
        "fields": entry.fields,
    }
