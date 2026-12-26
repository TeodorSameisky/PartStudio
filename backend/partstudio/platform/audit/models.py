import uuid

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Upper


class AuditEvent(models.Model):
    """One change. A database trigger refuses to change or delete rows."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+"
    )
    actor_label = models.CharField(max_length=200)  # the name at that time
    via = models.CharField(max_length=255, blank=True, default="")  # the AI client that they used
    action = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=40)
    entity_id = models.CharField(max_length=100)
    entity_label = models.CharField(max_length=300)
    # The fields that a change touched, in readable form.
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    # The whole content as evidence, for example of an approved revision.
    snapshot = models.JSONField(null=True)
    reason = models.TextField(blank=True)
    # What people can search for, written by the database once so that searching is fast.
    searchable = models.GeneratedField(
        expression=models.Func(
            *("entity_label", "actor_label", "reason", "before", "after"),
            function="audit_searchable",
        ),
        output_field=models.TextField(),
        db_persist=True,
    )

    class Meta:
        ordering = ["-at", "-id"]
        indexes = [
            models.Index(fields=["-at", "-id"], name="audit_newest"),
            models.Index(fields=["entity_type", "entity_id", "-at"], name="audit_entity"),
            models.Index(fields=["actor", "-at"], name="audit_actor"),
            GinIndex(OpClass(Upper("searchable"), name="gin_trgm_ops"), name="audit_words"),
        ]

    def __str__(self) -> str:
        return f"{self.at} {self.actor_label} {self.action} {self.entity_label}"
