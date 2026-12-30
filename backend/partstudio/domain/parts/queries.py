"""Find parts, also by the parameters of a category, and what the audit log says about them."""

from collections.abc import Iterable, Mapping
from uuid import UUID

from django.db import models
from django.db.models import Case, Count, Exists, F, OuterRef, Q, QuerySet, Subquery, When

from partstudio.core.errors import Invalid
from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import ManufacturerName, ManufacturerPart
from partstudio.domain.manufacturers.names import maker_key
from partstudio.domain.manufacturers.queries import manufacturer_events
from partstudio.domain.parts.avl import LISTED
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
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

SUGGESTIONS = 50  # the list scrolls, and shows small libraries completely
MOST_WORDS = 8
SHORTEST_MPN = 3  # fewer letters and digits are part of nearly every MPN


class PartStatus(models.TextChoices):
    APPROVED = "approved", "Approved"
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    DO_NOT_USE = "do_not_use", "Do not use"
    DISCARDED = "discarded", "Discarded"


def _discarded(prefix: str = "") -> Q:
    """The same as `Part.is_discarded`."""
    return Q(**{f"{prefix}current": None, f"{prefix}shown__state": State.DISCARDED})


def number_of_parts() -> Count:
    """For a query about categories or organisations. It leaves out discarded parts."""
    return Count("parts", filter=~_discarded("parts__"))


def has_words(text: str, uses: Iterable[State] = LISTED) -> Q:
    """Every word is part of the number, the description or an MPN of the part."""
    wanted = Q()
    for word in text.split()[:MOST_WORDS]:
        found = Q(kpn__icontains=word) | Q(shown__description__icontains=word)
        if len(key := match_key(word)) >= SHORTEST_MPN:
            listed = MpnUse.objects.filter(state__in=uses, manufacturer_part__key__contains=key)
            found |= Q(pk__in=listed.values("part"))
        wanted &= found
    return wanted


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
    """Parts by the words of the query, and by parameter values within a category.

    `values` holds conditions such as 10k, 1k..10k or <=1 by the ID of the parameter. `sort` is
    kpn, description or the ID of a parameter, with a minus for the other direction. `usable`
    leaves out parts that are marked “do not use”.

    Discarded parts only appear when they are asked for: by their status, or by the whole number,
    because no other part can get it.
    """
    parts = Part.objects.select_related("category", "organisation", "shown", "replaced_by")
    if organisation:
        parts = parts.filter(organisation=organisation)
    if usable:
        parts = parts.filter(do_not_use=False).exclude(_discarded())
    if query:
        parts = parts.filter(has_words(query))
    if status == PartStatus.DISCARDED:
        parts = parts.filter(_discarded())
    else:
        parts = parts.exclude(_discarded() & ~Q(kpn__iexact=query))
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
    shown = {part.pk: part.shown_id for part in parts}
    values = values_of(shown.values())
    return {part: values[revision] for part, revision in shown.items()}


def values_of(revisions: Iterable[UUID]) -> dict[UUID, dict[UUID, str]]:
    """The readable values of these revisions: {revision: {parameter: value}}."""
    found: dict[UUID, dict[UUID, str]] = {pk: {} for pk in revisions}
    values = ParameterValue.objects.filter(revision__in=list(found))
    for value in values.select_related("parameter"):
        found[value.revision_id][value.parameter_id] = value.shown
    return found


def suggest_mpns(part: Part, text: str) -> QuerySet[ManufacturerPart]:
    """MPNs not listed for the part. Every word must match the MPN, maker or description.

    Without any word, those that no part uses yet come first.
    """
    words = text.split()[:MOST_WORDS]
    if words and not any(match_key(word) for word in words):
        return ManufacturerPart.objects.none()
    listed = part.uses.filter(state__in=LISTED).values("manufacturer_part")
    found = ManufacturerPart.objects.exclude(state=State.DISCARDED).exclude(pk__in=listed)
    for word in words:
        wanted = Q(description__icontains=word)
        if key := match_key(word):
            names = ManufacturerName.objects.filter(key__contains=maker_key(word))
            wanted |= Q(key__contains=key) | Q(manufacturer__in=names.values("manufacturer"))
        found = found.filter(wanted)
    begins = Case(When(key__startswith=match_key(text), then=0), default=1)
    used = Exists(MpnUse.objects.filter(manufacturer_part=OuterRef("pk"), state__in=LISTED))
    order = (begins if words else used, "mpn", "manufacturer__name")
    return found.select_related("manufacturer").order_by(*order)[:SUGGESTIONS]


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
