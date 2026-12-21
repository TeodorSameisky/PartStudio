import uuid

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q


class Category(models.Model):
    """The first half of a part number, for example 1102 for resistors."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(
        max_length=4,
        unique=True,
        validators=[RegexValidator(r"^[0-9]{4}\Z", "Use exactly four digits.")],
        help_text="Four digits. It cannot be changed later.",
    )
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)
    active = models.BooleanField(default=True, help_text="New parts can be created.")
    # Only moves forward, so a number is never offered twice.
    next_number = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "categories"
        constraints = [
            models.CheckConstraint(condition=Q(code__regex=r"^[0-9]{4}$"), name="category_code")
        ]

    def __str__(self):
        return f"{self.code} {self.name}"


class NumberReservation(models.Model):
    """Numbers kept for parts that already have one. Automatic numbering skips them."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="reservations")
    first = models.PositiveIntegerField()
    last = models.PositiveIntegerField()
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    # A closed range accepts no more numbers but stays blocked.
    closed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ["first"]
        constraints = [
            models.CheckConstraint(
                condition=Q(first__gte=1) & Q(last__gte=F("first")), name="reservation_range"
            )
        ]

    def __str__(self):
        code = self.category.code
        return f"{format_kpn(code, self.first)} to {format_kpn(code, self.last)}"


def format_kpn(code, number):
    """1102-001. After 999 the number simply grows: 1102-1000."""
    return f"{code}-{number:03d}"


class Part(models.Model):
    """An internal part. Its number and category never change; it is never deleted."""

    class Origin(models.TextChoices):
        AUTOMATIC = "automatic", "Numbered by PartStudio"
        EXISTING = "existing", "Number from the previous library"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kpn = models.CharField(max_length=20, unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="parts")
    number = models.PositiveIntegerField()
    origin = models.CharField(max_length=10, choices=Origin.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    # The approved revision in use.
    current = models.ForeignKey(
        "PartRevision", null=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["category__code", "number"]
        constraints = [
            models.UniqueConstraint(fields=["category", "number"], name="part_number_once")
        ]

    def __str__(self):
        return self.kpn


class PartRevision(models.Model):
    """One version of a part's definition. Unchangeable once approved."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        IN_REVIEW = "in_review", "In review"
        APPROVED = "approved", "Approved"
        WITHDRAWN = "withdrawn", "Withdrawn"

    OPEN = (State.DRAFT, State.IN_REVIEW)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="revisions")
    revision = models.PositiveIntegerField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)
    description = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    change_reason = models.CharField(max_length=300, blank=True)

    # Everyone who wrote part of this revision. They may not approve it.
    editors = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+")
    # Counts every change, so nobody overwrites or approves something they did not see.
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    decision_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-revision"]
        constraints = [
            models.UniqueConstraint(fields=["part", "revision"], name="part_revision_once"),
            models.UniqueConstraint(
                fields=["part"],
                condition=Q(state__in=["draft", "in_review"]),
                name="part_one_open_revision",
            ),
        ]

    def __str__(self):
        return f"{self.part.kpn} revision {self.revision}"

    @property
    def is_open(self):
        return self.state in self.OPEN
