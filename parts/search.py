"""Search parts, also by the parameters of a category."""

from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from parts.models import Parameter, ParameterValue, Part, PartRevision
from parts.units import NotAValue, parse_filter


def find_parts(*, query="", status=""):
    """A part is found by its approved revision, or by the latest if none is approved."""
    revisions = PartRevision.objects.filter(part=OuterRef("pk")).order_by("-revision")
    parts = Part.objects.select_related("category", "current", "replaced_by").annotate(
        shown_id=Coalesce(F("current_id"), Subquery(revisions.values("pk")[:1])),
        open_state=Subquery(revisions.filter(state__in=PartRevision.OPEN).values("state")[:1]),
        shown_description=Coalesce(
            F("current__description"), Subquery(revisions.values("description")[:1])
        ),
    )
    if query:
        parts = parts.filter(Q(kpn__icontains=query) | Q(shown_description__icontains=query))
    if status == "approved":
        parts = parts.filter(current__isnull=False)
    elif status == "do_not_use":
        parts = parts.filter(do_not_use=True)
    elif status in PartRevision.OPEN:
        parts = parts.filter(open_state=status)
    return parts


class Filter:
    """One parameter as a search field and a column."""

    def __init__(self, parameter, text):
        self.parameter = parameter
        self.name = parameter.field_name
        self.text = text.strip()
        self.error = ""

    def apply(self, parts):
        if not self.text:
            return parts
        values = ParameterValue.objects.filter(
            revision=OuterRef("shown_id"), parameter=self.parameter
        )
        if self.parameter.kind == Parameter.Kind.NUMBER:
            try:
                conditions = parse_filter(self.text, self.parameter.unit)
            except NotAValue as error:
                self.error = str(error)
                return parts.none()
            values = values.filter(**{f"number__{key}": v for key, v in conditions.items()})
        elif self.parameter.kind == Parameter.Kind.CHOICE:
            values = values.filter(text=self.text)
        else:
            values = values.filter(text__icontains=self.text)
        return parts.filter(Exists(values))


def search(category, params):
    """The parts of a category, its filters, and the parameter the list is sorted by."""
    filters = [
        Filter(parameter, params.get(parameter.field_name, ""))
        for parameter in category.parameters.filter(active=True)
    ]
    parts = find_parts(query=params.get("q", "").strip(), status=params.get("status", ""))
    parts = parts.filter(category=category)
    for item in filters:
        parts = item.apply(parts)
    order = params.get("sort", "")
    for item in filters:
        if order.lstrip("-") == item.name:
            key = "number" if item.parameter.kind == Parameter.Kind.NUMBER else "text"
            value = ParameterValue.objects.filter(
                revision=OuterRef("shown_id"), parameter=item.parameter
            )
            parts = parts.annotate(sort_key=Subquery(value.values(key)[:1]))
            field = F("sort_key")
            down = order.startswith("-")
            by = field.desc(nulls_last=True) if down else field.asc(nulls_last=True)
            return parts.order_by(by, "number"), filters, order
    return parts, filters, ""


def with_values(page, filters):
    """Attach the parameter values to the parts of one page, in column order."""
    shown = [part.shown_id for part in page]
    found = {
        (value.revision_id, value.parameter_id): value.shown
        for value in ParameterValue.objects.filter(revision__in=shown).select_related("parameter")
    }
    for part in page:
        part.columns = [found.get((part.shown_id, item.parameter.pk), "") for item in filters]
