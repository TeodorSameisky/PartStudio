"""The library as an EDA tool shows it: approved parts with approved CAD data.

A tool gets everything about a part at once, because it cannot come back for more. The MPNs only
help to find a part. Which of them is bought is not decided in the schematic.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from django.db.models import Q, QuerySet

from partstudio.core.text import match_key
from partstudio.domain.cad.fitting import newest
from partstudio.domain.cad.models import ItemVersion, PartCad, Tool
from partstudio.domain.cad.values import parameters_of, value_of
from partstudio.domain.parts.models import MpnUse, Part
from partstudio.domain.parts.queries import values_for
from partstudio.platform.reviews.models import State

# Names that a tool has a meaning for, and the one of the part number.
RESERVED = {"reference", "value", "footprint", "datasheet", "description", "keywords", "kpn"}


@dataclass(frozen=True)
class Entry:
    part: Part
    symbol: ItemVersion
    footprint: ItemVersion | None
    value: str
    parameters: list[tuple[str, str]]  # names and readable values, in the order of the category
    mpns: list[str]  # the approved ones

    @property
    def description(self) -> str:
        """Begins with the warning, if the part should not be used any more."""
        text = self.part.shown.description
        return f"{self.part.warning}. {text}" if self.part.warning else text

    @property
    def fields(self) -> dict[str, str]:
        """What a schematic gets beside the fields that every symbol has."""
        own = {name: text for name, text in self.parameters if name.lower() not in RESERVED}
        return {"KPN": self.part.kpn, **own}


def offered(tool: str = Tool.KICAD) -> QuerySet[Part]:
    """Parts that a tool can use. Those marked “do not use” stay, for the designs that have them."""
    ready = PartCad.objects.filter(tool=tool, current__symbol__isnull=False)
    parts = Part.objects.filter(current__isnull=False, pk__in=ready.values("part"))
    return parts.select_related("category", "shown", "replaced_by")


def find_offered(query: str = "", category: str = "", tool: str = Tool.KICAD) -> QuerySet[Part]:
    """For new designs. Every word is part of the number, the description or an approved MPN."""
    parts = offered(tool).filter(do_not_use=False)
    if category:
        parts = parts.filter(category__code=category)
    for word in query.split():
        wanted = Q(kpn__icontains=word) | Q(shown__description__icontains=word)
        if key := match_key(word):
            uses = MpnUse.objects.filter(state=State.APPROVED, manufacturer_part__key__contains=key)
            wanted |= Q(pk__in=uses.values("part"))
        parts = parts.filter(wanted)
    return parts.order_by("kpn_order", "kpn")


def entries(parts: Iterable[Part], tool: str = Tool.KICAD) -> list[Entry]:
    """All in the same order, without those that the tool cannot use."""
    parts = list(parts)
    approved = PartCad.objects.filter(part__in=[part.pk for part in parts], tool=tool)
    cad = {row.part_id: row.current for row in approved.select_related("current")}
    # Thousands of parts share a few symbols, so each is read only once.
    items = {pk for one in cad.values() for pk in (one.symbol_id, one.footprint_id) if pk}
    versions = newest(items)
    parameters, known, mpns = parameters_of(parts), values_for(parts), _mpns(parts)
    found = []
    for part in parts:
        assignment, values = cad.get(part.pk), known[part.pk]
        if assignment is None or assignment.symbol_id is None:
            continue
        own = parameters.get(part.category_id, [])
        found.append(
            Entry(
                part=part,
                symbol=versions[assignment.symbol_id],
                footprint=versions[assignment.footprint_id] if assignment.footprint_id else None,
                value=assignment.value or value_of(part, own, values),
                parameters=[(one.name, values[one.pk]) for one in own if one.pk in values],
                mpns=mpns.get(part.pk, []),
            )
        )
    return found


def _mpns(parts: Iterable[Part]) -> dict[UUID, list[str]]:
    approved = MpnUse.objects.filter(part__in=[part.pk for part in parts], state=State.APPROVED)
    found: dict[UUID, list[str]] = {}
    for part, mpn in approved.values_list("part", "manufacturer_part__mpn"):
        found.setdefault(part, []).append(mpn)
    return found
