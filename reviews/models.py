"""Who should look at something before it is approved, and what was said about it."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

SUBJECTS = ("part_revision", "manufacturer_part", "source", "pcb_revision")


def _exactly_one(*names):
    condition = Q()
    for chosen in names:
        condition |= Q(**{f"{name}__isnull": name != chosen for name in names})
    return condition


class AboutSubject(models.Model):
    """Belongs to exactly one of the things that can be approved."""

    SUBJECT_PATHS = (  # everything needed to show their names
        "part_revision__part",
        "manufacturer_part__manufacturer",
        "source__part",
        "source__manufacturer_part__manufacturer",
        "pcb_revision__pcb",
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    part_revision = models.ForeignKey(
        "parts.PartRevision", null=True, blank=True, on_delete=models.PROTECT
    )
    manufacturer_part = models.ForeignKey(
        "sources.ManufacturerPart", null=True, blank=True, on_delete=models.PROTECT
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
                condition=_exactly_one(*SUBJECTS),
                name="%(class)s_one_subject",
            )
        ]

    @property
    def subject(self):
        return next(getattr(self, name) for name in SUBJECTS if getattr(self, f"{name}_id"))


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
                for name in SUBJECTS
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
