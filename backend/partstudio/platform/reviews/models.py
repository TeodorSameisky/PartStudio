from typing import ClassVar

from django.conf import settings
from django.db import models
from django.db.models import Q

from partstudio.core.models import Record
from partstudio.platform.files.models import StoredFile


class State(models.TextChoices):
    """The same for everything that is approved. No kind of record adds its own."""

    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    DISCARDED = "discarded", "Discarded"


OPEN = (State.DRAFT, State.IN_REVIEW)


class Reviewable(Record):
    """A record that some people prepare and somebody else approves."""

    # Also names the kind of record in the workflow and in the API.
    AUDIT_TYPE: ClassVar[str]

    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)
    # Counts every change, so nobody overwrites or approves something they did not see.
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    # The final decision. Returning a record for changes is not one.
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    decision_note = models.TextField(blank=True)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=Q(state__in=["draft", "in_review"], decided_at=None)
                | Q(state__in=["approved", "rejected", "discarded"], decided_at__isnull=False),
                name="%(class)s_decided",
            )
        ]

    @property
    def is_open(self) -> bool:
        return self.state in OPEN

    @property
    def is_approved(self) -> bool:
        return self.state == State.APPROVED


class AboutSubject(Record):
    """Belongs to a reviewable record of any kind.

    There is no foreign key, so a new kind needs no change here. Nothing that can be approved is
    ever deleted, so the reference cannot break.
    """

    subject_type = models.CharField(max_length=40)
    subject_id = models.UUIDField()

    class Meta:
        abstract = True


class Contributor(AboutSubject):
    """Someone who wrote part of a record. They may not approve it.

    Whoever also let an AI client write is there twice, so that reviewers know about it.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    via = models.CharField(max_length=255, blank=True, default="")  # the AI client that they used

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subject_type", "subject_id", "user", "via"], name="contributor_once"
            )
        ]
        indexes = [models.Index(fields=["user", "subject_type"], name="contributor_work")]


class ReviewRequest(AboutSubject):
    """Someone was asked to look at a record. It is a request, not a lock."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    asked_at = models.DateTimeField(auto_now_add=True)
    # The version that was answered. A later change makes the request due again.
    answered_version = models.PositiveIntegerField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["asked_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject_type", "subject_id", "user"], name="review_request_once"
            )
        ]
        indexes = [models.Index(fields=["user", "subject_type"], name="review_request_user")]


class Step(models.TextChoices):
    """What an entry of the conversation says."""

    COMMENT = "comment", "Comment"
    ASKED = "asked", "Asked to review"
    UNASKED = "unasked", "No longer asked to review"
    SUBMITTED = "submitted", "Sent for approval"
    TAKEN_BACK = "taken_back", "Taken back"
    RETURNED = "returned", "Returned for changes"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    DISCARDED = "discarded", "Discarded"
    RESTORED = "restored", "Restored"
    REVOKED = "revoked", "Approval ended"


class Entry(AboutSubject):
    """A comment or a step. Part of the record, so the database refuses to change or delete it."""

    step = models.CharField(max_length=10, choices=Step.choices)
    at = models.DateTimeField(auto_now_add=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField(max_length=4000, blank=True)
    via = models.CharField(max_length=255, blank=True, default="")  # the AI client that wrote it
    # Who was asked, or no longer is.
    person = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["at"]
        indexes = [models.Index(fields=["subject_type", "subject_id", "at"], name="entry_subject")]


class EntryImage(Record):
    """An image that somebody added to their words. It is as permanent as they are."""

    entry = models.ForeignKey(Entry, on_delete=models.PROTECT, related_name="images")
    position = models.PositiveSmallIntegerField()
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    preview = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    # In pixels, so that a page can keep the place free until the image is loaded.
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["entry", "position"], name="entry_image_position")
        ]
