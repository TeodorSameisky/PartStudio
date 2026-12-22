"""What a reviewer needs to see first: the difference from the last approved version."""

import re
from dataclasses import dataclass, field

from parts import parameters
from parts.models import PartRevision
from parts.search import find_parts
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

    @property
    def changed(self):
        return [row for row in self.rows if row.changed]

    @property
    def same(self):
        return [row for row in self.rows if not row.changed]


@dataclass
class BomChange:
    kpn: str
    description: str  # of the part, or from the BOM file if the part is not known
    before: str = ""  # the quantity; empty if the line did not exist
    after: str = ""
    references: list = field(default_factory=list)  # of an added or deleted line
    new_references: list = field(default_factory=list)  # of a changed line
    old_references: list = field(default_factory=list)
    known: bool = False  # the part exists


@dataclass
class BomDiff:
    added: list = field(default_factory=list)
    changed: list = field(default_factory=list)
    deleted: list = field(default_factory=list)
    unchanged: int = 0

    @property
    def sections(self):
        return [
            ("Added", "good", self.added),
            ("Changed", "wait", self.changed),
            ("Deleted", "bad", self.deleted),
        ]


@dataclass
class Comparison:
    name: object  # of the revision it is compared with
    groups: list = field(default_factory=list)
    bom: BomDiff | None = None

    @property
    def changes(self):
        rows = sum(row.changed for group in self.groups for row in group.rows)
        lines = sum(len(lines) for _, _, lines in self.bom.sections) if self.bom else 0
        return rows + lines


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
    return Comparison(base.revision, [Group("Value", rows)])


def compare_pcb(revision, base=None):
    """Only the differences, because a BOM can have hundreds of lines.

    Without a base it compares with the release before this revision.
    """
    base = base or _release_before(revision)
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
        _differences("Manufacturing files", _file_rows(base, revision)),
    ]
    return Comparison(base.name, groups, _compare_boms(base, revision))


def _release_before(revision):
    released = PcbRevision.objects.filter(
        pcb=revision.pcb_id, state=PcbRevision.State.RELEASED
    ).exclude(pk=revision.pk)
    if revision.is_released:
        released = released.filter(released_at__lt=revision.released_at)
    return released.order_by("-released_at").first()


def _differences(title, rows):
    changed = [row for row in rows if row.changed]
    return Group(title, changed, len(rows) - len(changed))


def _pairs(before, after):
    """Entries of two dicts with the same key, in the order of the new one."""
    return [(key, before.get(key), after.get(key)) for key in dict.fromkeys([*after, *before])]


def _references(text):
    return set(re.split(r"[\s,;]+", text)) - {""}


def _in_order(references):
    """R2 before R10."""

    def key(text):
        return [
            (not p.isdigit(), int(p) if p.isdigit() else p)
            for p in re.findall(r"[0-9]+|[^0-9]+", text)
        ]

    return sorted(references, key=key)


def _bom(revision):
    lines = {}
    for line in revision.lines.all():
        # Lines without a KPN are matched by their description.
        lines.setdefault((line.kpn, "" if line.kpn else line.description), []).append(line)
    return lines


def _amount(lines):
    return format(sum(line.quantity for line in lines).normalize(), "f")


def _all_references(lines):
    return _references(",".join(line.designators for line in lines))


def _compare_boms(base, revision):
    diff = BomDiff()
    for (kpn, _), old, new in _pairs(_bom(base), _bom(revision)):
        line = BomChange(kpn, (new or old)[0].description)
        was, now = _all_references(old or []), _all_references(new or [])
        line.before = _amount(old) if old else ""
        line.after = _amount(new) if new else ""
        if not old:
            line.references = _in_order(now)
            diff.added.append(line)
        elif not new:
            line.references = _in_order(was)
            diff.deleted.append(line)
        elif was != now or line.before != line.after:
            line.new_references, line.old_references = _in_order(now - was), _in_order(was - now)
            diff.changed.append(line)
        else:
            diff.unchanged += 1
    lines = [line for _, _, section in diff.sections for line in section]
    texts = dict(
        find_parts()
        .filter(kpn__in={line.kpn for line in lines})
        .values_list("kpn", "shown_description")
    )
    for line in lines:
        line.known = line.kpn in texts
        line.description = texts.get(line.kpn) or line.description
    return diff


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
