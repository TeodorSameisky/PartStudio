"""Risks in a BOM: lines that cannot be bought, may soon be hard to buy, or are not compliant."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from uuid import UUID

from django.db import models

from partstudio.domain.manufacturers.models import ENDING, ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.manufacturers.mpns import is_check_due
from partstudio.domain.parts.avl import approved_mpns
from partstudio.domain.parts.models import Part
from partstudio.domain.products.bom import parts_by_kpn
from partstudio.domain.products.usage import Need


class HealthTopic(models.TextChoices):
    """What is checked."""

    NUMBER = "number", "Approved part number"
    MPN = "mpn", "Approved MPN"
    LIFECYCLE = "lifecycle", "Availability"
    SOURCE = "source", "Second source"
    ROHS = "rohs", "RoHS"
    CHECKED = "checked", "Status check"


class HealthLevel(models.TextChoices):
    PROBLEM = "problem", "Problem"
    WARNING = "warning", "Warning"


@dataclass(frozen=True)
class Problem:
    topic: HealthTopic
    level: HealthLevel
    text: str


@dataclass
class HealthLine:
    need: Need
    description: str
    part: Part | None = None
    items: list[ManufacturerPart] = field(default_factory=list)  # approved MPNs
    problems: list[Problem] = field(default_factory=list)

    @property
    def rank(self) -> tuple[int, int, str]:
        serious = sum(problem.level == HealthLevel.PROBLEM for problem in self.problems)
        return (-serious, -len(self.problems), self.need.kpn)


@dataclass(frozen=True)
class Summary:
    """The result of one check for the whole BOM, in lines."""

    topic: HealthTopic
    problems: int
    warnings: int
    unknown: int  # could not be checked, because no MPN is approved


@dataclass(frozen=True)
class Health:
    lines: list[HealthLine]  # the worst first
    summaries: list[Summary]

    @property
    def problem_lines(self) -> list[HealthLine]:
        return [line for line in self.lines if line.problems]


def bom_health(needs: Iterable[Need]) -> Health:
    needs = list(needs)
    parts = parts_by_kpn(need.kpn for need in needs)
    items: dict[UUID, list[ManufacturerPart]] = approved_mpns(p.pk for p in parts.values())
    lines = []
    for need in needs:
        part = parts.get(need.kpn)
        line = HealthLine(need, need.description, part)
        if part:
            line.description, line.items = part.shown.description, items.get(part.pk, [])
        line.problems = list(_problems(line))
        lines.append(line)
    lines.sort(key=lambda line: line.rank)
    return Health(lines, [_summary(topic, lines) for topic in HealthTopic])


def _summary(topic: HealthTopic, lines: list[HealthLine]) -> Summary:
    found = [{one.level for one in line.problems if one.topic == topic} for line in lines]
    needs_mpn = topic not in (HealthTopic.NUMBER, HealthTopic.MPN)
    return Summary(
        topic=topic,
        problems=sum(HealthLevel.PROBLEM in levels for levels in found),
        warnings=sum(levels == {HealthLevel.WARNING} for levels in found),
        unknown=sum(not line.items for line in lines) if needs_mpn else 0,
    )


def _names(items: Iterable[ManufacturerPart]) -> str:
    return ", ".join(str(item) for item in items)


def _problems(line: HealthLine) -> Iterator[Problem]:
    if line.part is None:
        text = "Unknown part number" if line.need.kpn else "No part number"
        yield Problem(HealthTopic.NUMBER, HealthLevel.PROBLEM, text)
        return
    if line.part.do_not_use:
        yield Problem(HealthTopic.NUMBER, HealthLevel.PROBLEM, line.part.warning)
    if line.part.current_id is None:
        yield Problem(HealthTopic.NUMBER, HealthLevel.PROBLEM, "Part is not approved")
    if not line.items:
        yield Problem(HealthTopic.MPN, HealthLevel.PROBLEM, "No approved MPN")
        return
    yield from _lifecycle(line.items)
    yield from _second_source(line.items)
    yield from _rohs(line.items)
    if late := [item for item in line.items if is_check_due(item)]:
        yield Problem(HealthTopic.CHECKED, HealthLevel.WARNING, f"Status check due: {_names(late)}")


def _lifecycle(items: list[ManufacturerPart]) -> Iterator[Problem]:
    ending = [item for item in items if item.status in ENDING]
    if all(item.status == MpnStatus.OBSOLETE for item in items):
        yield Problem(HealthTopic.LIFECYCLE, HealthLevel.PROBLEM, "Every approved MPN is obsolete")
    elif len(ending) == len(items):
        text = "Every approved MPN is being discontinued"
        yield Problem(HealthTopic.LIFECYCLE, HealthLevel.PROBLEM, text)
    else:
        for item in ending:
            text = f"{item}: {item.get_status_display().lower()}"
            yield Problem(HealthTopic.LIFECYCLE, HealthLevel.WARNING, text)


def _second_source(items: list[ManufacturerPart]) -> Iterator[Problem]:
    usable = [item for item in items if item.status != MpnStatus.OBSOLETE]
    if len(usable) == 1:
        single = "Custom made, single source" if usable[0].custom_made else "Single source"
        yield Problem(HealthTopic.SOURCE, HealthLevel.WARNING, f"{single}: {usable[0]}")
    elif usable and len({item.manufacturer_id for item in usable}) == 1:
        text = f"Only one manufacturer: {usable[0].manufacturer}"
        yield Problem(HealthTopic.SOURCE, HealthLevel.WARNING, text)


def _rohs(items: list[ManufacturerPart]) -> Iterator[Problem]:
    """Any approved MPN may be fitted, so every one of them counts."""
    if wrong := [item for item in items if item.rohs == Rohs.NOT_COMPLIANT]:
        yield Problem(HealthTopic.ROHS, HealthLevel.PROBLEM, f"Not RoHS compliant: {_names(wrong)}")
    if unknown := [item for item in items if item.rohs == Rohs.UNKNOWN]:
        yield Problem(HealthTopic.ROHS, HealthLevel.WARNING, f"RoHS unknown: {_names(unknown)}")
    if exempt := [item for item in items if item.rohs == Rohs.EXEMPTION]:
        text = f"RoHS only with an exemption: {_names(exempt)}"
        yield Problem(HealthTopic.ROHS, HealthLevel.WARNING, text)
