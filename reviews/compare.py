"""What a reviewer needs to see first: the difference from the last approved version."""

import re
from dataclasses import dataclass, field

from parts import parameters
from parts.models import PartRevision
from products.models import PcbRevision


@dataclass(frozen=True)
class Row:
    name: str
    before: str | None  # None: did not exist
    after: str | None  # None: no longer exists
    changed: bool
    note: str = ""


@dataclass
class Group:
    title: str
    rows: list
    unchanged: int = 0  # rows left out because they are the same


@dataclass
class Comparison:
    before: object
    groups: list = field(default_factory=list)

    @property
    def changes(self):
        return sum(row.changed for group in self.groups for row in group.rows)


def compare_part(revision):
    """All values beside those of the approved revision before this one, if there is one."""
    approved = PartRevision.objects.filter(
        part=revision.part_id, state=PartRevision.State.APPROVED, revision__lt=revision.revision
    )
    base = approved.order_by("-revision").first()
    if base is None:
        return None

    def row(name, before, after):
        return Row(name, before, after, before != after)

    values = [
        Row(name, was or value, value, bool(was))
        for name, value, was in parameters.rows(revision, base)
    ]
    rows = [
        row("Description", base.description, revision.description),
        *values,
        row("Notes", base.notes, revision.notes),
    ]
    return Comparison(base, [Group("Value", rows)])


def compare_pcb(revision):
    """Only the differences, because a BOM can have hundreds of lines."""
    released = PcbRevision.objects.filter(
        pcb=revision.pcb_id, state=PcbRevision.State.RELEASED
    ).exclude(pk=revision.pk)
    if not revision.is_draft:
        released = released.filter(released_at__lt=revision.released_at)
    base = released.order_by("-released_at").first()
    if base is None:
        return None
    details = [
        Row(
            "Tag or commit",
            base.repository_ref,
            revision.repository_ref,
            base.repository_ref != revision.repository_ref,
        )
    ]
    groups = [
        _differences("Details", details),
        _differences("BOM", _bom_rows(base, revision)),
        _differences("Manufacturing files", _file_rows(base, revision)),
    ]
    return Comparison(base, groups)


def _differences(title, rows):
    changed = [row for row in rows if row.changed]
    return Group(title, changed, len(rows) - len(changed))


def _pairs(before, after):
    """Entries of two dicts with the same key, in the order of the new one."""
    return [(key, before.get(key), after.get(key)) for key in dict.fromkeys([*after, *before])]


def _references(text):
    return set(re.split(r"[\s,;]+", text.strip()))


def _bom(revision):
    lines = {}
    for line in revision.lines.all():
        # Lines without a KPN are matched by their description.
        lines.setdefault((line.kpn, "" if line.kpn else line.description), []).append(line)
    return lines


def _bom_rows(base, revision):
    def content(lines):
        return sum(line.quantity for line in lines), _references(
            ",".join(line.designators for line in lines)
        )

    def shown(lines):
        if lines is None:
            return None
        amount = format(content(lines)[0].normalize(), "f")
        references = ", ".join(line.designators for line in lines if line.designators)
        return f"{amount} × {references}" if references else f"{amount} ×"

    rows = []
    for (kpn, _), old, new in _pairs(_bom(base), _bom(revision)):
        changed = old is None or new is None or content(old) != content(new)
        note = (new or old)[0].description
        name = kpn or "No part number"
        rows.append(Row(name, shown(old), shown(new), changed, note))
    return rows


def _file_rows(base, revision):
    """Files keep their kind but often get a new name, so the content decides."""
    old = {item.file_id: item for item in base.files.all()}
    new = {item.file_id: item for item in revision.files.all()}
    rows = [
        Row(item.get_kind_display(), item.name, item.name, False)
        for key, item in new.items()
        if key in old
    ]
    gone = [item for key, item in old.items() if key not in new]
    for item in (item for key, item in new.items() if key not in old):
        same_kind = [other for other in gone if other.kind == item.kind]
        same_name = [other for other in same_kind if other.name.lower() == item.name.lower()]
        replaced = next(iter(same_name or same_kind), None)
        if replaced:
            gone.remove(replaced)
        rows.append(
            Row(
                item.get_kind_display(),
                replaced.name if replaced else None,
                item.name,
                True,
                "Same name, new content" if same_name else "",
            )
        )
    return rows + [Row(item.get_kind_display(), item.name, None, True) for item in gone]
