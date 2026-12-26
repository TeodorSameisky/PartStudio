"""Rules for a category's parameters and for the values of a part revision."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Max, Q, QuerySet

from partstudio.core.errors import Conflict, Invalid, Outdated
from partstudio.core.models import lock
from partstudio.domain.parts.models import (
    Category,
    Parameter,
    ParameterKind,
    ParameterValue,
    PartRevision,
)
from partstudio.domain.parts.units import PREFIXES, SCALED, NotAValue, clean_unit, parse
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

# Other fields in the history of a part.
RESERVED = ("revision", "description", "notes", "origin", "organisation", "category")
MOST_NAMED = 20  # choices in an error


def _state(parameter: Parameter) -> dict[str, Any]:
    return {
        "name": parameter.name,
        "kind": parameter.get_kind_display(),
        "unit": parameter.unit,
        "choices": parameter.choices,
        "required": parameter.required,
        "position": parameter.position,
        "in_use": parameter.active,
    }


@transaction.atomic
def save_parameter(
    actor: User,
    category: Category,
    parameter: Parameter | None = None,
    *,
    name: str,
    kind: str,
    unit: str = "",
    choices: Sequence[str] = (),
    required: bool = False,
    active: bool = True,
    position: int | None = None,
) -> Parameter:
    """Create or change a parameter. Kind and unit are fixed once a part has a value."""
    require(actor, Privilege.CATEGORY_MANAGE)
    category = lock(category)
    before = None
    if parameter:
        parameter = lock(parameter)
        before = _state(parameter)
    else:
        parameter = Parameter(category=category)
        if position is None:
            last = category.parameters.aggregate(last=Max("position"))["last"]
            position = (last or 0) + 1
    unit = clean_unit(unit) if kind == ParameterKind.NUMBER else ""
    if unit[:1] in PREFIXES and unit[1:] in SCALED:
        hint = f"Use {unit[1:]}. Values can still be entered in {unit}."
        raise Invalid(fields={"unit": hint})
    choices = list(dict.fromkeys(choice.strip() for choice in choices if choice.strip()))
    if kind != ParameterKind.CHOICE:
        choices = []
    elif not choices:
        raise Invalid(fields={"choices": "Enter at least one choice."})
    if name.strip().casefold() in RESERVED:
        raise Invalid(fields={"name": f"“{name.strip()}” is already a field of every part."})
    if (kind, unit) != (parameter.kind, parameter.unit) and parameter.values.exists():
        raise Conflict("Parts already have values, so the kind and unit are fixed.")
    parameter.name, parameter.kind, parameter.unit = name.strip(), kind, unit
    parameter.choices, parameter.required, parameter.active = choices, required, active
    if position is not None:
        parameter.position = position
    parameter.save_checked()
    if before is None:
        record(actor, "parameter.created", parameter, after=_state(parameter))
    else:
        record_change(actor, "parameter.changed", parameter, before, _state(parameter))
    return parameter


@transaction.atomic
def delete_parameter(actor: User, parameter: Parameter) -> None:
    require(actor, Privilege.CATEGORY_MANAGE)
    lock(parameter.category)
    parameter = lock(parameter)
    if parameter.values.exists():
        raise Conflict("Parts have values for this. Take it out of use instead.")
    record(actor, "parameter.deleted", parameter, before=_state(parameter))
    parameter.delete()


# --- Values of a revision --------------------------------------------------


def field_of(parameter_id: UUID) -> str:
    """How errors refer to a value."""
    return f"values.{parameter_id}"


def _read(parameter: Parameter, text: str) -> Decimal | None:
    """The number for a number parameter. Raises NotAValue."""
    if parameter.kind == ParameterKind.NUMBER:
        return parse(text, parameter.unit)
    if parameter.kind == ParameterKind.CHOICE and text not in parameter.choices:
        names = ", ".join(parameter.choices[:MOST_NAMED])
        more = len(parameter.choices) - MOST_NAMED
        raise NotAValue(f"Choose one of these: {names}{f' and {more} more' * (more > 0)}.")
    if len(text) > 200:
        raise NotAValue("Use at most 200 characters.")
    return None


def set_values(revision: PartRevision, values: Mapping[UUID, str]) -> None:
    """Set the given values, by the ID of the parameter. An empty text removes one.

    Call it while the revision's part is locked.
    """
    parameters = Parameter.objects.select_for_update().filter(
        category_id=revision.part.category_id, active=True
    )
    allowed = {parameter.pk: parameter for parameter in parameters}
    errors: dict[str, str] = {}
    for key, text in values.items():
        parameter, text = allowed.get(key), text.strip()
        if parameter is None:
            raise Outdated()  # the category was changed since the form was opened
        if not text:
            revision.values.filter(parameter=parameter).delete()
            continue
        try:
            number = _read(parameter, text)
        except NotAValue as error:
            errors[field_of(key)] = str(error)
            continue
        ParameterValue.objects.update_or_create(
            revision=revision, parameter=parameter, defaults={"text": text, "number": number}
        )
    if errors:
        raise Invalid(fields=errors)


def drop_other_values(revision: PartRevision) -> None:
    """The values of the category that the part had before it was corrected."""
    revision.values.exclude(parameter__category=revision.part.category_id).delete()


def copy_values(source: PartRevision, target: PartRevision) -> None:
    """Start a new revision with the values that are still possible."""
    values = source.values.select_related("parameter").filter(
        parameter__active=True, parameter__category=target.part.category_id
    )
    for value in values:
        parameter = value.parameter
        if parameter.kind == ParameterKind.CHOICE and value.text not in parameter.choices:
            continue
        ParameterValue.objects.create(
            revision=target, parameter=parameter, text=value.text, number=value.number
        )


def missing_values(revision: PartRevision) -> QuerySet[Parameter]:
    """What has to be filled in before the revision can be sent."""
    required = Parameter.objects.filter(
        category_id=revision.part.category_id, active=True, required=True
    )
    return required.exclude(pk__in=revision.values.values("parameter"))


def check_complete(revision: PartRevision) -> None:
    missing = missing_values(revision)
    if missing:
        names = ", ".join(parameter.name for parameter in missing)
        fields = {field_of(parameter.pk): "This is needed." for parameter in missing}
        raise Invalid(f"Fill in first: {names}.", fields=fields)


def shown_values(revision: PartRevision) -> dict[str, str]:
    """Parameter name to readable value, in the category's order."""
    values = revision.values.select_related("parameter")
    return {value.parameter.name: value.shown for value in values}


@dataclass(frozen=True)
class ValueRow:
    """One parameter of a revision, also if it has no value."""

    parameter: Parameter
    text: str  # as entered
    shown: str


def value_rows(revision: PartRevision) -> list[ValueRow]:
    """All parameters in use, and retired ones that still have a value here."""
    values = {value.parameter_id: value for value in revision.values.select_related("parameter")}
    parameters = Parameter.objects.filter(category_id=revision.part.category_id)
    rows = []
    for parameter in parameters.filter(Q(active=True) | Q(pk__in=list(values))):
        value = values.get(parameter.pk)
        rows.append(ValueRow(parameter, value.text if value else "", value.shown if value else ""))
    return rows
