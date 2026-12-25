from typing import ClassVar

from django.conf import settings
from django.core.validators import MinValueValidator, URLValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from partstudio.core.models import Record
from partstudio.domain.parts.models import Part
from partstudio.platform.files.models import Picture, StoredFile
from partstudio.platform.reviews.models import Reviewable, State

# --- PCBs ------------------------------------------------------------------


class Pcb(Record):
    """A board with its own EDA project. Several products can use it."""

    AUDIT_TYPE: ClassVar[str] = "pcb"

    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    repository_url = models.URLField(
        max_length=500, blank=True, validators=[URLValidator(schemes=["http", "https"])]
    )
    picture = models.OneToOneField(
        Picture, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # What is built: the newest release, or the latest draft of a PCB that was never released.
    current = models.ForeignKey(
        "PcbRevision", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name"]
        verbose_name = "PCB"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="pcb_name_once",
                violation_error_message="There is already a PCB with this name.",
            )
        ]

    def __str__(self) -> str:
        return self.name


class PcbRevision(Reviewable):
    """What is built: a BOM and manufacturing files. Fixed once it is released."""

    AUDIT_TYPE: ClassVar[str] = "pcb_revision"

    pcb = models.ForeignKey(Pcb, on_delete=models.PROTECT, related_name="revisions")
    name = models.CharField(max_length=20)  # for example A or 1.2
    notes = models.TextField(blank=True)  # what is new
    repository_ref = models.CharField(max_length=100, blank=True)  # a tag or commit
    bom_file = models.ForeignKey(
        StoredFile, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    bom_name = models.CharField(max_length=200, blank=True)
    not_fitted = models.PositiveIntegerField(default=0)  # rows of the file that were left out

    class Meta:
        verbose_name = "PCB revision"
        ordering = ["-created_at"]
        constraints = [
            *Reviewable.Meta.constraints,
            models.UniqueConstraint(
                "pcb",
                Lower("name"),
                name="pcb_revision_once",
                condition=~Q(state="discarded"),
                violation_error_message="This PCB already has a revision with this name.",
            ),
        ]
        indexes = [models.Index(fields=["state"], name="pcb_revision_state")]

    def __str__(self) -> str:
        return f"{self.pcb} revision {self.name}"

    @property
    def is_replaced(self) -> bool:
        """There is a newer release."""
        return self.state == State.APPROVED and self.pcb.current_id != self.pk


class BomLine(models.Model):
    """The KPN is kept as text, so a line finds its part even if that is entered later."""

    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="lines")
    kpn = models.CharField(max_length=60, blank=True, db_index=True)
    quantity = models.DecimalField(max_digits=16, decimal_places=4)
    designators = models.TextField(blank=True)
    description = models.CharField(max_length=300, blank=True)  # as in the uploaded file

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["revision", "kpn"], condition=~Q(kpn=""), name="bom_kpn_once"
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="bom_quantity"),
        ]

    def __str__(self) -> str:
        return f"{self.kpn} × {self.quantity}"


class PcbFileKind(models.TextChoices):
    FABRICATION = "fabrication", "PCB fabrication"
    PLACEMENT = "placement", "Pick and place"
    ASSEMBLY = "assembly", "Assembly"
    TEST = "test", "Test"
    OTHER = "other", "Other"


class PcbFile(Record):
    """A manufacturing file of a revision."""

    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="files")
    kind = models.CharField(max_length=20, choices=PcbFileKind.choices)
    name = models.CharField(max_length=200)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "file"
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(
                "revision",
                Lower("name"),
                name="pcb_file_once",
                violation_error_message="A file with this name exists already. Remove it first.",
            )
        ]

    def __str__(self) -> str:
        return self.name


class BomDownload(Record):
    """The BOM with approved MPNs exactly as someone downloaded it, for example for the EMS."""

    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="downloads")
    name = models.CharField(max_length=255)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "downloaded BOM"
        ordering = ["-at"]

    def __str__(self) -> str:
        return self.name


# --- Products --------------------------------------------------------------


class Tag(Record):
    """A free label, such as Servo X, HV or 20 A."""

    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="tag_name_once")]

    def __str__(self) -> str:
        return self.name


class Lifecycle(models.TextChoices):
    DEVELOPMENT = "development", "In development"
    ACTIVE = "active", "Active"
    NRND = "nrnd", "Not recommended for new designs"
    LAST_BUY = "last_buy", "Last time buy"
    DISCONTINUED = "discontinued", "Discontinued"


class Product(Record):
    AUDIT_TYPE: ClassVar[str] = "product"

    name = models.CharField(max_length=80)
    lifecycle = models.CharField(
        max_length=12, choices=Lifecycle.choices, default=Lifecycle.DEVELOPMENT
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="products")
    description = models.CharField(max_length=300, blank=True)
    picture = models.OneToOneField(
        Picture, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="product_name_once",
                violation_error_message="There is already a product with this name.",
            )
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_discontinued(self) -> bool:
        return self.lifecycle == Lifecycle.DISCONTINUED


class ProductPcb(Record):
    """A product contains this PCB, in whatever revision is current."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="pcbs")
    pcb = models.ForeignKey(Pcb, on_delete=models.PROTECT, related_name="uses")
    quantity = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "PCB of a product"
        ordering = ["pcb__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "pcb"], name="product_pcb_once"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="product_pcb_quantity"),
        ]

    def __str__(self) -> str:
        return f"{self.pcb} in {self.product}"


class ProductPart(Record):
    """A part that goes into a product without being on a PCB, such as a heatsink."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="parts")
    part = models.ForeignKey(Part, on_delete=models.PROTECT, related_name="in_products")
    quantity = models.DecimalField(max_digits=10, decimal_places=4, default=1)

    class Meta:
        verbose_name = "part of a product"
        ordering = ["part__kpn_order"]
        constraints = [
            models.UniqueConstraint(fields=["product", "part"], name="product_part_once"),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="product_part_quantity",
                violation_error_message="Enter a quantity above 0.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.part} in {self.product}"
