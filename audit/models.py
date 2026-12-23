import uuid

from django.conf import settings
from django.db import models

from accounts.privileges import Privilege
from audit.labels import LABELS

PRIVILEGES = dict(Privilege.choices)

# These record the whole content as evidence. Without a "before" it is a copy, not a change.
# The database function audit_searchable has the same list: change both.
COPIES = ("revision.started", "revision.approved", "pcb.released")


class AuditEvent(models.Model):
    """What changed, by whom. A database trigger prevents changing or deleting rows."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    actor_label = models.CharField(max_length=200)
    action = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=100)
    entity_label = models.CharField(max_length=300)
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    reason = models.TextField(blank=True)
    # What the page shows of an event, written by the database once so that searching is fast.
    searchable = models.GeneratedField(
        expression=models.Func(
            *("entity_label", "actor_label", "reason", "action", "before", "after"),
            function="audit_searchable",
        ),
        output_field=models.TextField(),
        db_persist=True,
    )

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["entity_type", "entity_id"])]

    def __str__(self):
        return f"{self.at} {self.actor_label} {self.action} {self.entity_label}"

    @property
    def label(self):
        return LABELS.get(self.action, self.action)

    @property
    def is_new(self):
        """Nothing to compare with, for example when an item was created."""
        return not self.before

    @property
    def changes(self):
        """The fields that differ, as (name, before, after) in readable form."""
        if self.is_new and self.action in COPIES:
            return []
        before, after = self.before or {}, self.after or {}
        names = sorted({*before, *after}, key=lambda name: (name not in FIRST, name.casefold()))
        rows = []
        for name in names:
            old, new = before.get(name), after.get(name)
            if isinstance(old, list) and isinstance(new, list):
                row = "", _difference(old, new)
            else:
                row = _readable(old), _readable(new)
            if row[0] != row[1]:
                rows.append((name.replace("_", " "), *row))
        return rows


FIRST = ("name", "description")


def _difference(old, new):
    """Only what was added to a list or removed from it."""
    parts = [
        ("added", [x for x in new if x not in old]),
        ("removed", [x for x in old if x not in new]),
    ]
    return "; ".join(f"{word} {_readable(items)}" for word, items in parts if items)


def _readable(value):
    if isinstance(value, list):
        return ", ".join(PRIVILEGES.get(item, str(item)) for item in value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "" if value is None else str(value)


def record(actor, action, entity, *, before=None, after=None, reason=""):
    """Write an audit event. Call it inside the transaction that makes the change."""
    return AuditEvent.objects.create(
        actor=actor,
        actor_label=str(actor) if actor else "system",
        action=action,
        entity_type=entity._meta.label_lower,
        entity_id=str(entity.pk),
        entity_label=str(entity)[:300],
        before=before,
        after=after,
        reason=reason,
    )
