"""Filters for the audit log."""

from datetime import date, datetime, time, timedelta
from uuid import UUID

from django.contrib.auth import get_user_model
from django.db.models import Q, QuerySet
from django.utils import timezone

from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.audit.vocabulary import areas, labels


def find_events(
    *,
    query: str = "",
    actor: UUID | None = None,
    by_system: bool = False,
    by_ai: bool = False,
    area: str = "",
    first: date | None = None,
    last: date | None = None,
) -> QuerySet[AuditEvent]:
    """Events that contain every word of the query. Both days are included."""
    events = AuditEvent.objects.select_related("actor")
    if by_system:
        events = events.filter(actor=None)
    elif actor:
        events = events.filter(actor=actor)
    if by_ai:
        events = events.exclude(via="")
    if area in areas:
        events = events.filter(entity_type__in=areas[area].types)
    if first:
        events = events.filter(at__gte=_start(first))
    if last and last < date.max:
        events = events.filter(at__lt=_start(last + timedelta(days=1)))
    for word in query.replace("\0", "").split():
        wanted = word.casefold()
        actions = [action for action, label in labels.items() if wanted in label.casefold()]
        events = events.filter(Q(searchable__icontains=word) | Q(action__in=actions))
    return events


def _start(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


def actors() -> list[tuple[UUID, str]]:
    """Everyone in the log, for the filter."""
    known = AuditEvent.objects.exclude(actor=None).order_by().values("actor")
    users = get_user_model().objects.filter(pk__in=known)
    return sorted(((user.pk, str(user)) for user in users), key=lambda row: row[1].casefold())
