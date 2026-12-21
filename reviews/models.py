"""Who should look at something before it is approved, and what was said about it."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class AboutSubject(models.Model):
    """Belongs to exactly one of the things that can be approved."""

    SUBJECTS = ("part_revision", "source", "pcb_revision")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    part_revision = models.ForeignKey(
        "parts.PartRevision", null=True, blank=True, on_delete=models.PROTECT
    )
    source = models.ForeignKey(
        "sources.ApprovedSource", null=True, blank=True, on_delete=models.PROTECT
    )
    pcb_revision = models.ForeignKey(
        "products.PcbRevision", null=True, blank=True, on_delete=models.PROTECT
    )

    class Meta:
        abstract = True
        default_related_name = "%(class)ss"
        constraints = [
            models.CheckConstraint(
                condition=Q(part_revision__isnull=False, source=None, pcb_revision=None)
                | Q(part_revision=None, source__isnull=False, pcb_revision=None)
                | Q(part_revision=None, source=None, pcb_revision__isnull=False),
                name="%(class)s_one_subject",
            )
        ]

    @property
    def subject(self):
        return self.part_revision or self.source or self.pcb_revision


class Reviewer(AboutSubject):
    """Someone who was asked to review something."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviews"
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    # The version that was reviewed. A later change makes the review due again.
    done_version = models.PositiveIntegerField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta(AboutSubject.Meta):
        ordering = ["assigned_at"]
        constraints = [
            *AboutSubject.Meta.constraints,
            *(
                models.UniqueConstraint(fields=[name, "user"], name=f"reviewer_once_{name}")
                for name in AboutSubject.SUBJECTS
            ),
        ]

    def __str__(self):
        return f"{self.user} for {self.subject}"


class Comment(AboutSubject):
    """Part of the record, so the database refuses to change or delete it."""

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    text = models.TextField(max_length=4000)

    class Meta(AboutSubject.Meta):
        ordering = ["at"]

    def __str__(self):
        return f"{self.author} on {self.subject}"
