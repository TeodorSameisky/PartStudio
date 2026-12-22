import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


def match_key(text):
    """Letters and digits only, so spelling variants of a name or MPN are found."""
    return "".join(c for c in text.casefold() if c.isalnum())


class Manufacturer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=150, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ManufacturerName(models.Model):
    """Every spelling that means this manufacturer, including its main name."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.CASCADE, related_name="names")
    name = models.CharField(max_length=150)
    key = models.CharField(max_length=150, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Status(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    PRELIMINARY = "preliminary", "Preliminary"
    ACTIVE = "active", "Active"
    NRND = "nrnd", "Not recommended for new designs"
    LAST_BUY = "last_buy", "Last time buy"
    OBSOLETE = "obsolete", "Obsolete"


ENDING = (Status.NRND, Status.LAST_BUY, Status.OBSOLETE)


class Rohs(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    COMPLIANT = "compliant", "Compliant"
    EXEMPTION = "exemption", "Compliant with exemption"
    NOT_COMPLIANT = "not_compliant", "Not compliant"


class ManufacturerPart(models.Model):
    """One MPN. Its status exists once and shows on every KPN that uses it.

    It is approved on its own. After that, parts can use it, which is approved per part.
    """

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        WAITING = "waiting", "Waiting for approval"
        APPROVED = "approved", "Approved"
        DISCARDED = "discarded", "Discarded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT, related_name="parts")
    mpn = models.CharField("MPN", max_length=100)
    key = models.CharField(max_length=100, db_index=True, editable=False)
    description = models.CharField(max_length=200, blank=True)
    datasheet_url = models.URLField("Datasheet link", max_length=500, blank=True)
    rohs = models.CharField("RoHS", max_length=15, choices=Rohs.choices, default=Rohs.UNKNOWN)
    custom_made = models.BooleanField(
        default=False,
        help_text="Made to our specification, for example magnetics. "
        "Distributors are not asked for prices.",
    )
    notes = models.TextField(blank=True)
    # Copied from the newest StatusRecord.
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.UNKNOWN)
    last_buy_date = models.DateField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    # Counts changes to the details, so nobody overwrites something they did not see.
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)
    # Everyone who wrote part of it before the approval. They may not approve it.
    editors = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["mpn", "manufacturer__name"]
        constraints = [
            models.UniqueConstraint(fields=["manufacturer", "mpn"], name="mpn_once_per_maker")
        ]

    def __str__(self):
        return f"{self.manufacturer} {self.mpn}"

    @property
    def status_tone(self):
        """The colour of the status dot."""
        if self.status == Status.OBSOLETE:
            return "bad"
        return {Status.ACTIVE: "good", Status.NRND: "wait", Status.LAST_BUY: "wait"}.get(
            self.status, ""
        )

    @property
    def rohs_tone(self):
        return {
            Rohs.COMPLIANT: "good",
            Rohs.EXEMPTION: "wait",
            Rohs.NOT_COMPLIANT: "bad",
        }.get(self.rohs, "")


class StatusRecord(models.Model):
    """One check of an MPN's status: what was found, where, and by whom."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    manufacturer_part = models.ForeignKey(
        ManufacturerPart, on_delete=models.PROTECT, related_name="status_history"
    )
    status = models.CharField(max_length=12, choices=Status.choices)
    last_buy_date = models.DateField(null=True, blank=True)
    source = models.CharField(
        max_length=300, help_text="Where you found this, for example the manufacturer's website."
    )
    at = models.DateTimeField(auto_now_add=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-at"]

    def __str__(self):
        return f"{self.manufacturer_part}: {self.get_status_display()}"


class ApprovedSource(models.Model):
    """The decision whether an approved MPN may be used for a KPN."""

    class State(models.TextChoices):
        PROPOSED = "proposed", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REMOVED = "removed", "Removed"

    OPEN = (State.PROPOSED, State.APPROVED)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    part = models.ForeignKey("parts.Part", on_delete=models.PROTECT, related_name="sources")
    manufacturer_part = models.ForeignKey(
        ManufacturerPart, on_delete=models.PROTECT, related_name="uses"
    )
    state = models.CharField(max_length=10, choices=State.choices, default=State.PROPOSED)
    restriction = models.CharField(max_length=300, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    proposed_at = models.DateTimeField(auto_now_add=True)
    proposed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    decision_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["proposed_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["part", "manufacturer_part"],
                condition=Q(state__in=["proposed", "approved"]),
                name="source_open_once",
            )
        ]

    def __str__(self):
        return f"{self.manufacturer_part} for {self.part}"
