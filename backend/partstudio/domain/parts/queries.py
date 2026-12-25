"""Find parts, also by the parameters of a category, and what the audit log says about them."""

from collections.abc import Iterable, Mapping
from uuid import UUID

from django.db import models
from django.db.models import Case, Exists, F, OuterRef, Q, QuerySet, Subquery, When

from partstudio.core.errors import Invalid
from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import ManufacturerName, ManufacturerPart
from partstudio.domain.manufacturers.names import maker_key
from partstudio.domain.manufacturers.queries import manufacturer_events
from partstudio.domain.parts.avl import LISTED
from partstudio.domain.parts.models import (
    Category,
    Organisation,
    Parameter,
    ParameterKind,
    ParameterValue,
    Part,
    PartRevision,
)
from partstudio.domain.parts.parameters import field_of
from partstudio.domain.parts.units import NotAValue, parse_filter
from partstudio.platform.audit.log import about
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.reviews.models import OPEN, State

SUGGESTIONS = 10


class PartStatus(models.TextChoices):
    APPROVED = "approved", "Approved"
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    DO_NOT_USE = "do_not_use", "Do not use"


def find_parts(
    *,
    query: str = "",
    status: str = "",
    category: Category | None = None,
    organisation: Organisation | None = None,
    values: Mapping[UUID, str] | None = None,
    sort: str = "",
    usable: bool = False,
) -> QuerySet[Part]:
    """Parts by number or description, and by parameter values within a category.

    `values` holds conditions such as 10k, 1k..10k or <=1 by the ID of the parameter. `sort` is
    kpn, description or the ID of a parameter, with a minus for the other direction. `usable`
    leaves out parts that are marked “do not use”.
    """
    parts = Part.objects.select_related("category", "organisation", "shown", "replaced_by")
    if organisation:
        parts = parts.filter(organisation=organisation)
    if usable:
        parts = parts.filter(do_not_use=False)
    if query:
        parts = parts.filter(Q(kpn__icontains=query) | Q(shown__description__icontains=query))
    if status == PartStatus.APPROVED:
        parts = parts.filter(current__isnull=False)
    elif status == PartStatus.DO_NOT_USE:
        parts = parts.filter(do_not_use=True)
    elif status in OPEN:
        parts = parts.filter(revisions__state=status)  # there is at most one
    if category is None:
        return _sorted(parts, sort, {})
    parameters = {parameter.pk: parameter for parameter in category.parameters.all()}
    errors = {}
    for key, text in (values or {}).items():
        if key in parameters and text.strip():
            try:
                parts = parts.filter(_has_value(parameters[key], text.strip()))
            except NotAValue as error:
                errors[field_of(key)] = str(error)
    if errors:
        raise Invalid(fields=errors)
    return _sorted(parts.filter(category=category), sort, parameters)


def _has_value(parameter: Parameter, text: str) -> Exists:
    values = ParameterValue.objects.filter(revision=OuterRef("shown"), parameter=parameter)
    if parameter.kind == ParameterKind.NUMBER:
        conditions = parse_filter(text, parameter.unit)
        return Exists(values.filter(**{f"number__{key}": v for key, v in conditions.items()}))
    if parameter.kind == ParameterKind.CHOICE:
        return Exists(values.filter(text=text))
    return Exists(values.filter(text__icontains=text))


def _sorted(
    parts: QuerySet[Part], sort: str, parameters: Mapping[UUID, Parameter]
) -> QuerySet[Part]:
    down, name = sort.startswith("-"), sort.removeprefix("-")
    order = [F("kpn_order"), F("kpn")]
    parameter = next((p for key, p in parameters.items() if str(key) == name), None)
    if name == "description":
        order.insert(0, F("shown__description"))
    elif parameter:
        column = "number" if parameter.kind == ParameterKind.NUMBER else "text"
        value = ParameterValue.objects.filter(revision=OuterRef("shown"), parameter=parameter)
        parts = parts.annotate(sort_value=Subquery(value.values(column)[:1]))
        order.insert(0, F("sort_value"))
    return parts.order_by(
        *(field.desc(nulls_last=True) if down else field.asc(nulls_last=True) for field in order)
    )


def open_states(parts: Iterable[Part]) -> dict[UUID, str]:
    """Which of these parts have a draft, or a revision in review."""
    revisions = PartRevision.objects.filter(part__in=[part.pk for part in parts], state__in=OPEN)
    return dict(revisions.order_by().values_list("part", "state"))


def values_for(parts: Iterable[Part]) -> dict[UUID, dict[UUID, str]]:
    """The readable values of each part's shown revision: {part: {parameter: value}}."""
    by_revision = {part.shown_id: part.pk for part in parts}
    found: dict[UUID, dict[UUID, str]] = {pk: {} for pk in by_revision.values()}
    values = ParameterValue.objects.filter(revision__in=list(by_revision))
    for value in values.select_related("parameter"):
        found[by_revision[value.revision_id]][value.parameter_id] = value.shown
    return found


def suggest_mpns(part: Part, text: str) -> QuerySet[ManufacturerPart]:
    """Approved MPNs not listed for the part. Every word must match MPN, maker or description."""
    words = text.split()[:8]
    if not any(match_key(word) for word in words):
        return ManufacturerPart.objects.none()
    listed = part.uses.filter(state__in=LISTED).values("manufacturer_part")
    found = ManufacturerPart.objects.filter(state=State.APPROVED).exclude(pk__in=listed)
    for word in words:
        wanted = Q(description__icontains=word)
        if key := match_key(word):
            names = ManufacturerName.objects.filter(key__contains=maker_key(word))
            wanted |= Q(key__contains=key) | Q(manufacturer__in=names.values("manufacturer"))
        found = found.filter(wanted)
    first = Case(When(key__startswith=match_key(text), then=0), default=1)
    found = found.select_related("manufacturer").order_by(first, "mpn", "manufacturer__name")
    return found[:SUGGESTIONS]


# --- History ---------------------------------------------------------------


def events_of_part(part: Part) -> QuerySet[AuditEvent]:
    """The part, its revisions and MPNs, and status checks while an MPN was listed."""
    uses = list(part.uses.select_related("manufacturer_part"))
    wanted = about([part]) | about(part.revisions.all()) | about(uses)
    for use in uses:
        listed = Q(at__gte=use.created_at)
        if use.decided_at and not use.is_approved:
            listed &= Q(at__lte=use.decided_at)
        wanted |= about([use.manufacturer_part]) & Q(action="mpn.status") & listed
    return AuditEvent.objects.filter(wanted)


def events_of_mpn(item: ManufacturerPart) -> QuerySet[AuditEvent]:
    """The MPN, its use for parts, and changes to its manufacturer since it exists."""
    wanted = about([item]) | about(item.uses.all()) | manufacturer_events(item)
    return AuditEvent.objects.filter(wanted)
