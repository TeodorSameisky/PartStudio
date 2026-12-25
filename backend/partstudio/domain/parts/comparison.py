"""What a reviewer needs to see first: the difference from the approved revision."""

from dataclasses import dataclass

from partstudio.domain.parts.models import Organisation, PartRevision
from partstudio.domain.parts.parameters import value_rows
from partstudio.platform.reviews.models import State


@dataclass(frozen=True)
class FieldChange:
    name: str
    before: str
    after: str

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass(frozen=True)
class PartComparison:
    base: PartRevision | None  # nothing was approved before the first revision
    fields: list[FieldChange]


def approved_before(revision: PartRevision) -> PartRevision | None:
    """The approved revision that this one replaces, or replaced."""
    earlier = PartRevision.objects.filter(
        part=revision.part_id, state=State.APPROVED, number__lt=revision.number
    )
    return earlier.order_by("-number").first()


def compare_part(revision: PartRevision) -> PartComparison:
    """Every value beside the approved one. A first revision is compared with nothing."""
    base = approved_before(revision)
    before = {row.parameter: row.shown for row in value_rows(base)} if base else {}
    after = {row.parameter: row.shown for row in value_rows(revision)}
    every = sorted({*before, *after}, key=lambda parameter: (parameter.position, parameter.name))
    fields = [
        FieldChange("Description", base.description if base else "", revision.description),
        *(FieldChange(item.name, before.get(item, ""), after.get(item, "")) for item in every),
        FieldChange("Notes", base.notes if base else "", revision.notes),
    ]
    return PartComparison(base, fields if base else [*_identity(revision), *fields])


def _identity(revision: PartRevision) -> list[FieldChange]:
    """The first approval makes this final, so the reviewer has to see it."""
    part = revision.part
    found = [FieldChange("Category", "", str(part.category))]
    if Organisation.objects.exclude(pk=part.organisation_id).exists():
        found.append(FieldChange("Organisation", "", str(part.organisation)))
    return found
