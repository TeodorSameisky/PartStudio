"""Risks in a BOM: lines that cannot be bought, may soon be hard to buy, or are not compliant."""

from collections import defaultdict
from dataclasses import dataclass, field

from costs.calculate import lines_of
from parts.search import find_parts
from sources.models import ENDING, ApprovedSource, ManufacturerPart, Rohs, Status
from sources.services import check_due

BAD, WARN = "bad", "wait"  # also the colour of the status dot
CHECKS = {
    "number": "Approved part number",
    "mpn": "Approved MPN",
    "lifecycle": "Availability",
    "source": "Second source",
    "rohs": "RoHS",
    "checked": "Status check",
}


@dataclass(frozen=True)
class Problem:
    check: str
    level: str
    text: str


@dataclass
class HealthLine:
    kpn: str
    description: str
    part: object = None
    items: list = field(default_factory=list)  # approved MPNs
    problems: list = field(default_factory=list)

    @property
    def rank(self):
        bad = sum(problem.level == BAD for problem in self.problems)
        return (-bad, -len(self.problems), self.kpn)


@dataclass
class Check:
    code: str
    name: str
    bad: int
    warn: int
    unknown: int  # lines that could not be checked, because no MPN is approved


@dataclass
class Health:
    lines: list
    checks: list

    @property
    def problem_lines(self):
        return [line for line in self.lines if line.problems]


def bom_health(revisions, others=()):
    """Check every part of PCB revisions, given as (revision, number per unit), and others."""
    demand = lines_of(revisions, others)
    parts = {p.kpn: p for p in find_parts().filter(kpn__in=[line.kpn for line in demand])}
    links = ApprovedSource.objects.filter(
        part__in=[part.pk for part in parts.values()], state=ApprovedSource.State.APPROVED
    ).select_related("manufacturer_part__manufacturer")
    items = defaultdict(list)
    for link in links:
        items[link.part_id].append(link.manufacturer_part)
    every = {item.pk for found in items.values() for item in found}
    due = set(check_due(ManufacturerPart.objects.filter(pk__in=every)).values_list("pk", flat=True))

    lines = []
    for wanted in demand:
        part = parts.get(wanted.kpn)
        line = HealthLine(wanted.kpn, wanted.description, part)
        if part:
            line.description = part.shown_description
            line.items = items[part.pk]
        line.problems = list(_problems(line, due))
        lines.append(line)
    lines.sort(key=lambda line: line.rank)
    return Health(lines, [_summary(code, name, lines) for code, name in CHECKS.items()])


def _summary(code, name, lines):
    levels = []
    for line in lines:
        found = {problem.level for problem in line.problems if problem.check == code}
        levels.append(BAD if BAD in found else WARN if found else "")
    unknown = 0 if code in ("number", "mpn") else sum(not line.items for line in lines)
    return Check(code, name, levels.count(BAD), levels.count(WARN), unknown)


def _names(items):
    return ", ".join(str(item) for item in items)


def _problems(line, due):
    if line.part is None:
        text = "Unknown part number" if line.kpn else "No part number"
        yield Problem("number", BAD, text)
        return
    if line.part.do_not_use:
        yield Problem("number", BAD, line.part.warning)
    if line.part.current_id is None:
        yield Problem("number", BAD, "Part is not approved")
    if not line.items:
        yield Problem("mpn", BAD, "No approved MPN")
        return
    yield from _lifecycle(line.items)
    yield from _second_source(line.items)
    yield from _rohs(line.items)
    if late := [item for item in line.items if item.pk in due]:
        yield Problem("checked", WARN, f"Status check due: {_names(late)}")


def _lifecycle(items):
    ending = [item for item in items if item.status in ENDING]
    if all(item.status == Status.OBSOLETE for item in items):
        yield Problem("lifecycle", BAD, "Every approved MPN is obsolete")
    elif len(ending) == len(items):
        yield Problem("lifecycle", BAD, "Every approved MPN is being discontinued")
    else:
        for item in ending:
            yield Problem("lifecycle", WARN, f"{item}: {item.get_status_display().lower()}")


def _second_source(items):
    usable = [item for item in items if item.status != Status.OBSOLETE]
    if len(usable) == 1:
        custom = "Custom made, single source" if usable[0].custom_made else "Single source"
        yield Problem("source", WARN, f"{custom}: {usable[0]}")
    elif usable and len({item.manufacturer_id for item in usable}) == 1:
        yield Problem("source", WARN, f"Only one manufacturer: {usable[0].manufacturer}")


def _rohs(items):
    """Any approved MPN may be fitted, so every one of them counts."""
    if wrong := [item for item in items if item.rohs == Rohs.NOT_COMPLIANT]:
        yield Problem("rohs", BAD, f"Not RoHS compliant: {_names(wrong)}")
    if unknown := [item for item in items if item.rohs == Rohs.UNKNOWN]:
        yield Problem("rohs", WARN, f"RoHS unknown: {_names(unknown)}")
    if exempt := [item for item in items if item.rohs == Rohs.EXEMPTION]:
        yield Problem("rohs", WARN, f"RoHS only with an exemption: {_names(exempt)}")
