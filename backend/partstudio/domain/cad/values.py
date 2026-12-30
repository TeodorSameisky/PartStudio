"""The value that a schematic shows beside a part, such as 10 kΩ."""

from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from partstudio.domain.parts.models import Parameter, ParameterKind, Part, PartRevision
from partstudio.domain.parts.queries import values_for


def automatic_values(parts: Iterable[Part]) -> dict[UUID, str]:
    """For parts without a text of their own."""
    parts = list(parts)
    parameters, known = parameters_of(parts), values_for(parts)
    return {
        part.pk: value_of(part.shown, parameters.get(part.category_id, ()), known[part.pk])
        for part in parts
    }


def parameters_of(parts: Iterable[Part]) -> dict[UUID, list[Parameter]]:
    """The parameters of their categories, in the order that an administrator gave them."""
    categories = {part.category_id for part in parts}
    found: dict[UUID, list[Parameter]] = {}
    for parameter in Parameter.objects.filter(category__in=categories, active=True):
        found.setdefault(parameter.category_id, []).append(parameter)
    return found


def value_of(
    revision: PartRevision, parameters: Sequence[Parameter], known: Mapping[UUID, str]
) -> str:
    """The first parameter if it is a number with a unit, and otherwise the description."""
    if parameters:
        first = parameters[0]
        if first.kind == ParameterKind.NUMBER and first.unit and known.get(first.pk):
            return known[first.pk]
    return revision.description
