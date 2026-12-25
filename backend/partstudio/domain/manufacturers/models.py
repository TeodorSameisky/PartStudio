from typing import ClassVar

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Upper

from partstudio.core.models import Record
from partstudio.platform.reviews.models import Reviewable


class Manufacturer(Record):
    AUDIT_TYPE: ClassVar[str] = "manufacturer"

    name = models.CharField(max_length=150, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ManufacturerName(Record):
    """Every spelling that means this manufacturer, including its main name."""

    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.CASCADE, related_name="names")
    name = models.CharField(max_length=150)
    key = models.CharField(max_length=150, unique=True)

    class Meta:
        ordering = ["name"]
        indexes = [GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="maker_name_words")]

    def __str__(self) -> str:
        return self.name


class MpnStatus(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    PRELIMINARY = "preliminary", "Preliminary"
    ACTIVE = "active", "Active"
    NRND = "nrnd", "Not recommended for new designs"
    LAST_BUY = "last_buy", "Last time buy"
    OBSOLETE = "obsolete", "Obsolete"


ENDING = (MpnStatus.NRND, MpnStatus.LAST_BUY, MpnStatus.OBSOLETE)


class Rohs(models.TextChoices):
    UNKNOWN = "unknown", "Unknown"
    COMPLIANT = "compliant", "Compliant"
    EXEMPTION = "exemption", "Compliant with exemption"
    NOT_COMPLIANT = "not_compliant", "Not compliant"


class ManufacturerPart(Reviewable):
    """One MPN. Its status exists once and shows on every part that uses it.

    It is approved on its own. After that parts can use it, which is approved per part.
    """

    AUDIT_TYPE: ClassVar[str] = "mpn"

    manufacturer = models.ForeignKey(Manufacturer, on_delete=models.PROTECT, related_name="parts")
    mpn = models.CharField("MPN", max_length=100)
    key = models.CharField(max_length=100, editable=False)  # letters and digits only
    description = models.CharField(max_length=200, blank=True)
    datasheet_url = models.URLField("datasheet link", max_length=500, blank=True)
    rohs = models.CharField("RoHS", max_length=15, choices=Rohs.choices, default=Rohs.UNKNOWN)
    # Made to our specification, for example magnetics. Distributors are not asked for prices.
    custom_made = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    # Copied from the newest StatusRecord.
    status = models.CharField(max_length=12, choices=MpnStatus.choices, default=MpnStatus.UNKNOWN)
    last_buy_date = models.DateField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "MPN"
        ordering = ["mpn", "manufacturer__name"]
        constraints = [
            *Reviewable.Meta.constraints,
            models.UniqueConstraint(fields=["manufacturer", "mpn"], name="mpn_once_per_maker"),
        ]
        indexes = [
            models.Index(fields=["key"], name="mpn_key"),
            models.Index(fields=["state"], name="mpn_state"),
            GinIndex(OpClass("key", name="gin_trgm_ops"), name="mpn_key_words"),
            GinIndex(OpClass(Upper("description"), name="gin_trgm_ops"), name="mpn_words"),
        ]

    def __str__(self) -> str:
        return f"{self.manufacturer} {self.mpn}"


class StatusRecord(Record):
    """One check of an MPN's status: what was found, where, and by whom. Never changed."""

    manufacturer_part = models.ForeignKey(
        ManufacturerPart, on_delete=models.PROTECT, related_name="status_history"
    )
    status = models.CharField(max_length=12, choices=MpnStatus.choices)
    last_buy_date = models.DateField(null=True, blank=True)
    source = models.CharField(max_length=300)  # for example the manufacturer's website
    at = models.DateTimeField(auto_now_add=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-at"]

    def __str__(self) -> str:
        return f"{self.manufacturer_part}: {self.get_status_display()}"
