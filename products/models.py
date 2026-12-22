import uuid

from django.conf import settings
from django.core.validators import URLValidator
from django.db import models
from django.db.models.functions import Lower

from files.models import StoredFile


class Tag(models.Model):
    """A free label, such as Servo X, HV or 20 A."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="tag_name_once")]

    def __str__(self):
        return self.name


class Pcb(models.Model):
    """A board with its own EDA project. Several products can use it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    repository_url = models.URLField(
        "repository",
        max_length=500,
        blank=True,
        validators=[URLValidator(schemes=["http", "https"])],
        help_text="Web address of the repository with the EDA project.",
    )
    # Changes with the picture, so browsers can keep it. Empty: no picture.
    picture_key = models.CharField(max_length=16, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name"]
        verbose_name = "PCB"
        constraints = [models.UniqueConstraint(Lower("name"), name="pcb_name_once")]

    def __str__(self):
        return self.name


class PcbRevision(models.Model):
    """What is built: a BOM and manufacturing files. Fixed once released."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        WAITING = "waiting", "Waiting for approval"
        RELEASED = "released", "Released"
        DISCARDED = "discarded", "Discarded"

    KEPT = (State.DRAFT, State.WAITING, State.RELEASED)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pcb = models.ForeignKey(Pcb, on_delete=models.PROTECT, related_name="revisions")
    name = models.CharField("revision", max_length=20, help_text="For example A or 1.2.")
    notes = models.TextField("what is new", blank=True)
    repository_ref = models.CharField(
        "tag or commit",
        max_length=100,
        blank=True,
        help_text="The state of the repository this revision was made from.",
    )
    bom_file = models.ForeignKey(
        StoredFile, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    bom_name = models.CharField(max_length=200, blank=True)
    not_fitted = models.PositiveIntegerField(default=0)  # BOM rows left out
    editors = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+")
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                "pcb",
                Lower("name"),
                name="pcb_revision_once",
                condition=~models.Q(state="discarded"),
            ),
            models.CheckConstraint(
                condition=models.Q(state__in=["draft", "waiting", "discarded"], released_at=None)
                | models.Q(state="released", released_at__isnull=False),
                name="pcb_revision_released_at",
            ),
        ]

    def __str__(self):
        return f"{self.pcb} revision {self.name}"

    @property
    def is_draft(self):
        """Can be edited."""
        return self.state == self.State.DRAFT

    @property
    def is_released(self):
        return self.state == self.State.RELEASED

    @property
    def is_discarded(self):
        return self.state == self.State.DISCARDED


class BomDownload(models.Model):
    """The BOM with approved MPNs exactly as someone downloaded it, for example for the EMS."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="downloads")
    name = models.CharField(max_length=255)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-at"]

    def __str__(self):
        return self.name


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
                fields=["revision", "kpn"], condition=~models.Q(kpn=""), name="bom_kpn_once"
            ),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="bom_quantity"),
        ]

    def __str__(self):
        return f"{self.kpn} × {self.amount}"

    @property
    def amount(self):
        return format(self.quantity.normalize(), "f")


class PcbFile(models.Model):
    """A manufacturing file of a revision."""

    class Kind(models.TextChoices):
        FABRICATION = "fabrication", "PCB fabrication"
        PLACEMENT = "placement", "Pick and place"
        ASSEMBLY = "assembly", "Assembly"
        TEST = "test", "Test"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="files")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    name = models.CharField(max_length=200)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint("revision", Lower("name"), name="pcb_file_once")]

    def __str__(self):
        return self.name


class Lifecycle(models.TextChoices):
    DEVELOPMENT = "development", "In development"
    ACTIVE = "active", "Active"
    NRND = "nrnd", "Not recommended for new designs"
    LAST_BUY = "last_buy", "Last time buy"
    DISCONTINUED = "discontinued", "Discontinued"


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    lifecycle = models.CharField(
        max_length=12, choices=Lifecycle.choices, default=Lifecycle.DEVELOPMENT
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="products")
    description = models.CharField(max_length=300, blank=True)
    # Changes with the picture, so browsers can keep it. Empty: no picture.
    picture_key = models.CharField(max_length=16, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="product_name_once")]

    def __str__(self):
        return self.name

    @property
    def is_discontinued(self):
        return self.lifecycle == Lifecycle.DISCONTINUED

    @property
    def lifecycle_tone(self):
        """The colour of the status dot."""
        return {
            Lifecycle.ACTIVE: "good",
            Lifecycle.NRND: "wait",
            Lifecycle.LAST_BUY: "wait",
            Lifecycle.DISCONTINUED: "bad",
        }.get(self.lifecycle, "")


class ProductPicture(models.Model):
    """Apart from the product, so that lists do not load pictures."""

    product = models.OneToOneField(
        Product, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    content = models.BinaryField()
    thumbnail = models.BinaryField()

    def __str__(self):
        return str(self.product)


class PcbPicture(models.Model):
    """Apart from the PCB, so that lists do not load pictures."""

    pcb = models.OneToOneField(Pcb, on_delete=models.CASCADE, primary_key=True, related_name="+")
    content = models.BinaryField()
    thumbnail = models.BinaryField()

    def __str__(self):
        return str(self.pcb)


class ProductPcb(models.Model):
    """A product contains this PCB, in whatever revision is current (see usage.built_with)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="pcbs")
    pcb = models.ForeignKey(Pcb, on_delete=models.PROTECT, related_name="uses")
    quantity = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["pcb__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "pcb"], name="product_pcb_once"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="product_pcb_quantity"),
        ]

    def __str__(self):
        return f"{self.pcb} in {self.product}"


class ProductPart(models.Model):
    """A part that goes into a product without being on a PCB, such as a heatsink."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="parts")
    part = models.ForeignKey("parts.Part", on_delete=models.PROTECT, related_name="in_products")
    quantity = models.DecimalField(max_digits=10, decimal_places=4, default=1)

    class Meta:
        ordering = ["part__category__code", "part__number"]
        constraints = [
            models.UniqueConstraint(fields=["product", "part"], name="product_part_once"),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0), name="product_part_quantity"
            ),
        ]

    def __str__(self):
        return f"{self.part} in {self.product}"

    @property
    def amount(self):
        return format(self.quantity.normalize(), "f")
