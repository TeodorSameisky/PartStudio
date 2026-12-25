"""What a reviewer needs to see first: the difference from the last release.

Only differences are listed, because a BOM can have hundreds of lines.
"""

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from partstudio.core.text import in_natural_order, split_references
from partstudio.domain.products.bom import parts_by_kpn
from partstudio.domain.products.models import BomLine, PcbFile, PcbRevision
from partstudio.platform.reviews.models import State


@dataclass
class LineChange:
    kpn: str
    description: str  # of the part, or from the BOM file if the part is not known
    known: bool = False  # the part exists
    before: Decimal | None = None  # the quantity, if the line existed
    after: Decimal | None = None
    references: list[str] = field(default_factory=list)  # of an added or deleted line
    new_references: list[str] = field(default_factory=list)  # of a changed line
    old_references: list[str] = field(default_factory=list)


@dataclass
class BomChanges:
    added: list[LineChange] = field(default_factory=list)
    changed: list[LineChange] = field(default_factory=list)
    deleted: list[LineChange] = field(default_factory=list)
    unchanged: int = 0


@dataclass(frozen=True)
class FileChange:
    kind: str
    before: str | None  # the name, if there was such a file
    after: str | None
    same_name: bool = False  # only the content is new


@dataclass(frozen=True)
class PcbComparison:
    base: PcbRevision
    bom: BomChanges
    files: list[FileChange]
    unchanged_files: int


def release_before(revision: PcbRevision) -> PcbRevision | None:
    """The release that this revision replaces, or replaced."""
    released = PcbRevision.objects.filter(pcb=revision.pcb_id, state=State.APPROVED)
    released = released.exclude(pk=revision.pk)
    if revision.is_approved and revision.decided_at:
        released = released.filter(decided_at__lt=revision.decided_at)
    return released.order_by("-decided_at").first()


def compare_pcb(revision: PcbRevision, base: PcbRevision | None = None) -> PcbComparison | None:
    """With another revision, or with the release before this one if there is one."""
    base = base or release_before(revision)
    if base is None:
        return None
    files, unchanged = _compare_files(base, revision)
    return PcbComparison(base, _compare_boms(base, revision), files, unchanged)


def _pairs[K: Hashable, V](
    before: Mapping[K, V], after: Mapping[K, V]
) -> list[tuple[K, V | None, V | None]]:
    """Entries of two dicts with the same key, in the order of the new one."""
    return [(key, before.get(key), after.get(key)) for key in dict.fromkeys([*after, *before])]


def _bom(revision: PcbRevision) -> dict[tuple[str, str], list[BomLine]]:
    """Lines without a KPN are matched by their description."""
    lines: dict[tuple[str, str], list[BomLine]] = {}
    for line in revision.lines.all():
        lines.setdefault((line.kpn, "" if line.kpn else line.description), []).append(line)
    return lines


def _quantity(lines: Iterable[BomLine]) -> Decimal:
    return sum((line.quantity for line in lines), Decimal(0))


def _references(lines: Iterable[BomLine]) -> set[str]:
    return {item for line in lines for item in split_references(line.designators)}


def _compare_boms(base: PcbRevision, revision: PcbRevision) -> BomChanges:
    changes = BomChanges()
    for (kpn, _), old, new in _pairs(_bom(base), _bom(revision)):
        was, now = _references(old or []), _references(new or [])
        line = LineChange(kpn, (new or old or [])[0].description)
        line.before = _quantity(old) if old else None
        line.after = _quantity(new) if new else None
        if not old:
            line.references = in_natural_order(now)
            changes.added.append(line)
        elif not new:
            line.references = in_natural_order(was)
            changes.deleted.append(line)
        elif was != now or line.before != line.after:
            line.new_references = in_natural_order(now - was)
            line.old_references = in_natural_order(was - now)
            changes.changed.append(line)
        else:
            changes.unchanged += 1
    lines = [*changes.added, *changes.changed, *changes.deleted]
    parts = parts_by_kpn(line.kpn for line in lines)
    for line in lines:
        if part := parts.get(line.kpn):
            line.known, line.description = True, part.shown.description
    return changes


def _compare_files(base: PcbRevision, revision: PcbRevision) -> tuple[list[FileChange], int]:
    """Files keep their kind but often get a new name, so the content decides."""
    old = {item.file_id: item for item in base.files.all()}
    new = {item.file_id: item for item in revision.files.all()}
    gone = [item for key, item in old.items() if key not in new]
    changes = []
    for item in (item for key, item in new.items() if key not in old):
        replaced = _replaced_by(item, gone)
        if replaced:
            gone.remove(replaced)
        changes.append(
            FileChange(
                kind=item.kind,
                before=replaced.name if replaced else None,
                after=item.name,
                same_name=bool(replaced) and _same_name(item, replaced),
            )
        )
    changes += [FileChange(item.kind, item.name, None) for item in gone]
    return changes, len(old.keys() & new.keys())


def _same_name(item: PcbFile, other: PcbFile | None) -> bool:
    return other is not None and item.name.casefold() == other.name.casefold()


def _replaced_by(item: PcbFile, gone: list[PcbFile]) -> PcbFile | None:
    """The file that `item` replaces: with the same name, or at least of the same kind."""
    same_kind = [other for other in gone if other.kind == item.kind]
    same_name = [other for other in same_kind if _same_name(item, other)]
    return next(iter(same_name or same_kind), None)
