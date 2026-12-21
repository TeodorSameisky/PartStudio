"""Rules for a category's parameters and for the values of a part revision."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from parts.models import Category, Parameter, ParameterValue
from parts.units import PREFIXES, SCALED, NotAValue, clean_unit, parse

RESERVED = ("revision", "description", "notes", "origin")  # other fields in the history


def _state(parameter):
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
    actor,
    category,
    parameter=None,
    *,
    name,
    kind,
    unit="",
    choices=(),
    required=False,
    active=True,
    position=None,
):
    """Create or change a parameter. Kind and unit are fixed once a part has a value."""
    require(actor, Privilege.CATEGORY_MANAGE)
    category = Category.objects.select_for_update().get(pk=category.pk)
    before = None
    if parameter:
        parameter = Parameter.objects.select_for_update().get(pk=parameter.pk, category=category)
        before = _state(parameter)
    else:
        parameter = Parameter(category=category)
        if position is None:
            position = (category.parameters.aggregate(last=Max("position"))["last"] or 0) + 1
    unit = clean_unit(unit) if kind == Parameter.Kind.NUMBER else ""
    if unit[:1] in PREFIXES and unit[1:] in SCALED:
        raise ValidationError({"unit": f"Use {unit[1:]}. Values can still be entered in {unit}."})
    choices = list(dict.fromkeys(c.strip() for c in choices if c.strip()))
    if kind != Parameter.Kind.CHOICE:
        choices = []
    elif not choices:
        raise ValidationError({"choices": "Enter at least one choice."})
    if name.strip().casefold() in RESERVED:
        raise ValidationError({"name": f"“{name}” is already a field of every part."})
    if (kind, unit) != (parameter.kind, parameter.unit) and parameter.values.exists():
        raise ValidationError("Parts already have values, so the kind and unit are fixed.")
    parameter.name, parameter.kind, parameter.unit = name.strip(), kind, unit
    parameter.choices, parameter.required, parameter.active = choices, required, active
    if position is not None:
        parameter.position = position
    parameter.full_clean()
    parameter.save()
    after = _state(parameter)
    if before != after:
        action = "parameter.changed" if before else "parameter.created"
        record(actor, action, parameter, before=before, after=after)
    return parameter


@transaction.atomic
def delete_parameter(actor, parameter):
    require(actor, Privilege.CATEGORY_MANAGE)
    Category.objects.select_for_update().get(pk=parameter.category_id)
    parameter = Parameter.objects.select_for_update().get(pk=parameter.pk)
    if parameter.values.exists():
        raise ValidationError("Parts have values for this. Take it out of use instead.")
    record(actor, "parameter.deleted", parameter, before=_state(parameter))
    parameter.delete()


# --- Values of a revision --------------------------------------------------


def read_value(parameter, text):
    """The number for a number parameter, otherwise None. Raises NotAValue."""
    if parameter.kind == Parameter.Kind.NUMBER:
        return parse(text, parameter.unit)
    if parameter.kind == Parameter.Kind.CHOICE and text not in parameter.choices:
        raise NotAValue("Choose one of the listed values.")
    if len(text) > 200:
        raise NotAValue("Use at most 200 characters.")
    return None


def set_values(revision, values):
    """Replace the given values, a dict of parameter id to text. Empty removes one.

    Call it while the revision's part is locked.
    """
    allowed = {
        p.pk: p
        for p in Parameter.objects.select_for_update().filter(
            category_id=revision.part.category_id, active=True
        )
    }
    errors = {}
    for key, text in values.items():
        parameter, text = allowed.get(key), text.strip()
        if parameter is None:
            raise ValidationError("A parameter was changed in the meantime. Try again.")
        if not text:
            revision.values.filter(parameter=parameter).delete()
            continue
        try:
            number = read_value(parameter, text)
        except NotAValue as error:
            errors[parameter.field_name] = str(error)
            continue
        ParameterValue.objects.update_or_create(
            revision=revision, parameter=parameter, defaults={"text": text, "number": number}
        )
    if errors:
        raise ValidationError(errors)


def copy_values(source, target):
    """Start a new revision with the values that are still possible."""
    for value in source.values.select_related("parameter").filter(parameter__active=True):
        parameter = value.parameter
        if parameter.kind == Parameter.Kind.CHOICE and value.text not in parameter.choices:
            continue
        ParameterValue.objects.create(
            revision=target, parameter=parameter, text=value.text, number=value.number
        )


def check_complete(revision):
    present = revision.values.values("parameter")
    missing = Parameter.objects.filter(
        category_id=revision.part.category_id, active=True, required=True
    ).exclude(pk__in=present)
    if missing:
        names = ", ".join(parameter.name for parameter in missing)
        raise ValidationError(f"Fill in first: {names}.")


def shown_values(revision):
    """Parameter name to readable value, in the category's order."""
    values = revision.values.select_related("parameter")
    return {value.parameter.name: value.shown for value in values}


def rows(revision, previous=None):
    """For the part page: (name, value, earlier value if it differs), in order."""
    now = {value.parameter_id: value.shown for value in revision.values.select_related("parameter")}
    old = {}
    if previous:
        old = {v.parameter_id: v.shown for v in previous.values.select_related("parameter")}
    category = Parameter.objects.filter(category_id=revision.part.category_id)
    result = []
    for parameter in category.filter(Q(active=True) | Q(pk__in=[*now, *old])):
        value, earlier = now.get(parameter.pk, ""), old.get(parameter.pk, "")
        changed = previous is not None and value != earlier
        result.append((parameter.name, value, (earlier or "Not set") if changed else ""))
    return result
