"""Filters for the audit log."""

from datetime import date, datetime, time, timedelta
from functools import reduce
from operator import or_

from django.contrib.auth import get_user_model
from django.db.models import Q, TextField
from django.db.models.expressions import RawSQL
from django.utils import timezone

from audit.labels import LABELS
from audit.models import COPIES, PRIVILEGES, AuditEvent

SYSTEM = "system"  # events without a user

AREAS = {
    "parts": ("Parts", ["parts.part", "parts.partrevision"]),
    "mpns": (
        "MPNs",
        ["sources.approvedsource", "sources.manufacturerpart", "sources.manufacturer"],
    ),
    "categories": (
        "Categories",
        ["parts.category", "parts.parameter", "parts.numberreservation"],
    ),
    "products": ("Products", ["products.product", "products.family"]),
    "pcbs": ("PCBs", ["products.pcb", "products.pcbrevision"]),
    "costs": (
        "Costs",
        ["costs.quote", "costs.purchase", "costs.exchangerate", "prices.provider"],
    ),
    "access": (
        "Users and access",
        [
            *("accounts.user", "accounts.role", "accounts.groupmapping"),
            *("connections.connection", "connections.allowedprivilege"),
        ],
    ),
}

# Names and values of the fields that differ, because the page shows only those.
CHANGED = """(
    SELECT string_agg(concat_ws(' ', replace(name, '_', ' '), old ->> name, new ->> name), ' ')
    FROM (SELECT coalesce("audit_auditevent"."before", '{}') AS old,
                 coalesce("audit_auditevent"."after", '{}') AS new) AS states,
         jsonb_object_keys(old || new) AS name
    WHERE NOT ("audit_auditevent"."before" IS NULL AND "audit_auditevent"."action" = ANY(%s))
      AND coalesce(old ->> name, '') <> coalesce(new ->> name, '')
)"""


def find_events(*, query="", user="", area="", first=None, last=None):
    """Events with every word of the query in what the page shows. Both days are included."""
    events = AuditEvent.objects.all()
    if user == SYSTEM:
        events = events.filter(actor=None)
    elif user:
        events = events.filter(actor=user)
    if area:
        events = events.filter(entity_type__in=AREAS[area][1])
    if first:
        events = events.filter(at__gte=_start(first))
    if last and last < date.max:
        events = events.filter(at__lt=_start(last + timedelta(days=1)))
    words = query.replace("\0", "").split()
    if words:
        # The SQL is constant. The words are passed as parameters below.
        changed = RawSQL(CHANGED, (list(COPIES),), output_field=TextField())  # noqa: S611
        events = events.annotate(changed=changed)
    for word in words:
        wanted = word.casefold()
        actions = [action for action, label in LABELS.items() if wanted in label.casefold()]
        privileges = [code for code, label in PRIVILEGES.items() if wanted in label.casefold()]
        events = events.filter(
            Q(entity_label__icontains=word)
            | Q(actor_label__icontains=word)
            | Q(reason__icontains=word)
            | Q(changed__icontains=word)
            | Q(action__in=actions)
            | reduce(or_, (Q(changed__icontains=code) for code in privileges), Q(pk__in=[]))
        )
    return events


def _start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def people():
    """(value, name) of everyone in the log, for the filter."""
    known = AuditEvent.objects.exclude(actor=None).order_by().values("actor")
    users = get_user_model().objects.filter(pk__in=known)
    found = sorted(((str(user.pk), str(user)) for user in users), key=lambda row: row[1].casefold())
    if AuditEvent.objects.filter(actor=None).exists():
        found.append((SYSTEM, "System"))
    return found
