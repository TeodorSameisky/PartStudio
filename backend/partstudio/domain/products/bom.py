"""A BOM together with what PartStudio knows about its parts now."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from django.db import models

from partstudio.domain.manufacturers.models import MpnStatus
from partstudio.domain.parts.models import MpnUse, Part
from partstudio.domain.products.models import BomLine, PcbRevision
from partstudio.platform.reviews.models import State


class LineProblem(models.TextChoices):
    """Why a line cannot be bought as it is."""

    NO_NUMBER = "no_number", "No part number"
    UNKNOWN_NUMBER = "unknown_number", "Unknown number"
    DO_NOT_USE = "do_not_use", "Do not use"
    NOT_APPROVED = "not_approved", "Not approved"
    NO_MPN = "no_mpn", "No approved MPN"
    OBSOLETE = "obsolete", "Every MPN is obsolete"


@dataclass(frozen=True)
class KnownLine:
    """A BOM line with its part and the MPNs approved for it now."""

    kpn: str
    quantity: Decimal
    designators: str
    description: str
    part: Part | None = None
    uses: list[MpnUse] = field(default_factory=list)

    @property
    def problem(self) -> LineProblem | None:
        if self.part is None:
            return LineProblem.UNKNOWN_NUMBER if self.kpn else LineProblem.NO_NUMBER
        if self.part.do_not_use:
            return LineProblem.DO_NOT_USE
        if self.part.current_id is None:
            return LineProblem.NOT_APPROVED
        if not self.uses:
            return LineProblem.NO_MPN
        if all(use.manufacturer_part.status == MpnStatus.OBSOLETE for use in self.uses):
            return LineProblem.OBSOLETE
        return None


def parts_by_kpn(kpns: Iterable[str]) -> dict[str, Part]:
    """Also those that were discarded, so that a BOM can say so."""
    found = Part.objects.filter(kpn__in=set(kpns))
    related = ("category", "organisation", "shown", "replaced_by")
    return {part.kpn: part for part in found.select_related(*related)}


def approved_uses(parts: Iterable[Part]) -> dict[UUID, list[MpnUse]]:
    """The approved MPNs of each part. Those that can still be bought come first."""
    uses = MpnUse.objects.filter(part__in=[part.pk for part in parts], state=State.APPROVED)
    found: dict[UUID, list[MpnUse]] = {}
    for use in uses.select_related("manufacturer_part__manufacturer"):
        found.setdefault(use.part_id, []).append(use)
    for listed in found.values():
        listed.sort(key=lambda use: use.manufacturer_part.status == MpnStatus.OBSOLETE)
    return found


def known_lines(revision: PcbRevision) -> list[KnownLine]:
    return look_up(BomLine.objects.filter(revision=revision))


def look_up(lines: Iterable[BomLine]) -> list[KnownLine]:
    """Lines of any BOM, also of a file that nobody has stored yet."""
    lines = list(lines)
    parts = parts_by_kpn(line.kpn for line in lines)
    uses = approved_uses(parts.values())
    return [_known(line, parts.get(line.kpn), uses) for line in lines]


def _known(line: BomLine, part: Part | None, uses: dict[UUID, list[MpnUse]]) -> KnownLine:
    return KnownLine(
        kpn=line.kpn,
        quantity=line.quantity,
        designators=line.designators,
        description=part.shown.description if part else line.description,
        part=part,
        uses=uses.get(part.pk, []) if part else [],
    )


def count_problems(lines: Iterable[KnownLine]) -> list[tuple[LineProblem, int]]:
    """How many lines have each problem, the most frequent first."""
    return Counter(line.problem for line in lines if line.problem).most_common()
