"""Do all symbols fit their footprints after a change? Also those of parts it does not name."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from django.db.models import Count, Q

from partstudio.domain.cad.checks import Findings, check_pair
from partstudio.domain.cad.models import CadRevision, ItemVersion, LibraryItem, PartCad
from partstudio.platform.reviews.models import OPEN


@dataclass(frozen=True)
class Pair:
    """A symbol with its footprint, in the versions that would be valid after the change."""

    symbol: ItemVersion | None
    footprint: ItemVersion | None
    parts: int  # that use both, or will
    findings: Findings

    def __str__(self) -> str:
        return " with ".join(str(side.item) for side in (self.symbol, self.footprint) if side)


def pairs_of(revision: CadRevision) -> list[Pair]:
    """Everything that has to fit together once this is approved."""
    changed = {version.item_id: version for version in revision.versions.select_related("item")}
    parts: dict[tuple[UUID | None, UUID | None], int] = {}
    own = list(revision.assignments.all())
    for assignment in own:
        key = (assignment.symbol_id, assignment.footprint_id)
        parts[key] = parts.get(key, 0) + 1
    others = PartCad.objects.filter(
        Q(current__symbol__in=changed) | Q(current__footprint__in=changed), tool=revision.tool
    ).exclude(part__in=[assignment.part_id for assignment in own])
    for symbol, footprint, count in others.values_list(
        "current__symbol", "current__footprint"
    ).annotate(count=Count("pk")):
        parts[symbol, footprint] = parts.get((symbol, footprint), 0) + count

    used = {item for pair in parts for item in pair}
    for item, version in changed.items():
        if item not in used:  # nobody uses it yet
            alone = (item, None) if version.item.kind == "symbol" else (None, item)
            parts[alone] = 0
    versions = newest({item for pair in parts for item in pair if item}) | changed
    found = []
    for (symbol_id, footprint_id), count in parts.items():
        symbol = versions.get(symbol_id) if symbol_id else None
        footprint = versions.get(footprint_id) if footprint_id else None
        name = footprint.item.name if footprint else ""
        findings = check_pair(
            symbol.facts if symbol else None, footprint.facts if footprint else None, name
        )
        found.append(Pair(symbol, footprint, count, findings))
    return sorted(found, key=lambda pair: (-pair.parts, str(pair.symbol), str(pair.footprint)))


def newest(items: Iterable[UUID]) -> dict[UUID, ItemVersion]:
    """The approved version of each item, or the one that waits to be the first."""
    rows = LibraryItem.objects.filter(pk__in=list(items)).select_related(
        "shown__item", "shown__revision"
    )
    return {
        item.pk: item.shown for item in rows if item.current_id or item.shown.revision.state in OPEN
    }
