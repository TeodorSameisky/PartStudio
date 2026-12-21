import uuid

from django.conf import settings
from django.db import models

from audit.labels import LABELS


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

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["entity_type", "entity_id"])]

    def __str__(self):
        return f"{self.at} {self.actor_label} {self.action} {self.entity_label}"

    @property
    def label(self):
        return LABELS.get(self.action, self.action)

    def changes(self):
        """The fields that differ, as (name, before, after) in readable form."""
        before, after = self.before or {}, self.after or {}
        rows = [
            (name.replace("_", " "), _readable(before.get(name)), _readable(after.get(name)))
            for name in dict.fromkeys([*before, *after])
        ]
        return [row for row in rows if row[1] != row[2]]


def _readable(value):
    if isinstance(value, list):
        return ", ".join(map(str, value))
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
