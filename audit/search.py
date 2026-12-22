"""Filters for the audit log."""

from django.contrib.auth import get_user_model
from django.db.models import Q, TextField
from django.db.models.expressions import RawSQL

from audit.labels import LABELS
from audit.models import AuditEvent

SYSTEM = "system"  # events without a user

# Names and values of the fields that differ, because the page shows only those.
CHANGED = """(
    SELECT string_agg(concat_ws(' ', replace(name, '_', ' '), old ->> name, new ->> name), ' ')
    FROM (SELECT coalesce("audit_auditevent"."before", '{}') AS old,
                 coalesce("audit_auditevent"."after", '{}') AS new) AS states,
         jsonb_object_keys(old || new) AS name
    WHERE coalesce(old ->> name, '') <> coalesce(new ->> name, '')
)"""


def find_events(*, query="", user=""):
    """Events by one user that contain every word of the query in what the page shows."""
    events = AuditEvent.objects.all()
    if user == SYSTEM:
        events = events.filter(actor=None)
    elif user:
        events = events.filter(actor=user)
    words = query.replace("\0", "").split()
    if words:
        # The SQL is constant. The words are passed as parameters below.
        changed = RawSQL(CHANGED, (), output_field=TextField())  # noqa: S611
        events = events.annotate(changed=changed)
    for word in words:
        actions = [
            action for action, label in LABELS.items() if word.casefold() in label.casefold()
        ]
        events = events.filter(
            Q(entity_label__icontains=word)
            | Q(actor_label__icontains=word)
            | Q(reason__icontains=word)
            | Q(changed__icontains=word)
            | Q(action__in=actions)
        )
    return events


def people():
    """(value, name) of everyone in the log, for the filter."""
    known = AuditEvent.objects.exclude(actor=None).order_by().values("actor")
    users = get_user_model().objects.filter(pk__in=known)
    found = sorted(((str(user.pk), str(user)) for user in users), key=lambda row: row[1].casefold())
    if AuditEvent.objects.filter(actor=None).exists():
        found.append((SYSTEM, "System"))
    return found
