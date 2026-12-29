"""Prices that people received are kept for good. Distributor prices are only kept for a while."""

from decimal import Decimal
from typing import ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from partstudio.core.models import Record
from partstudio.core.money import CURRENCIES
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import Part
from partstudio.domain.products.models import PcbRevision
from partstudio.platform.files.models import StoredFile

CURRENCY_CHOICES = [(code, code) for code in CURRENCIES]


class OfferKind(models.TextChoices):
    OFFER = "offer", "Offer from a manufacturer or distributor"
    EMS = "ems", "EMS price"


class Offer(Record):
    """Prices for one MPN or KPN, or a price list with many. Never edited, only replaced."""

    AUDIT_TYPE: ClassVar[str] = "offer"

    kind = models.CharField(max_length=10, choices=OfferKind.choices, default=OfferKind.OFFER)
    supplier = models.CharField(max_length=150)
    supplier_key = models.CharField(max_length=150, editable=False, db_index=True)
    reference = models.CharField(max_length=100, blank=True)  # the supplier's offer number
    offered_on = models.DateField(default=timezone.localdate)
    valid_until = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    file = models.ForeignKey(
        StoredFile, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    file_name = models.CharField(max_length=200, blank=True)
    skipped = models.JSONField(default=list, blank=True)  # rows of the file that were not stored
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-offered_on", "-created_at"]

    def __str__(self) -> str:
        return f"{self.supplier} {self.reference or self.offered_on}"

    @property
    def expired(self) -> bool:
        return bool(self.valid_until and self.valid_until < timezone.localdate())


class OfferPrice(models.Model):
    """The price of one piece when buying at least this quantity."""

    offer = models.ForeignKey(Offer, on_delete=models.PROTECT, related_name="prices")
    manufacturer_part = models.ForeignKey(
        ManufacturerPart, null=True, blank=True, on_delete=models.PROTECT, related_name="offered"
    )
    part = models.ForeignKey(
        Part, null=True, blank=True, on_delete=models.PROTECT, related_name="offered"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(max_digits=18, decimal_places=8)

    class Meta:
        ordering = ["quantity"]
        constraints = [
            models.CheckConstraint(
                condition=Q(manufacturer_part__isnull=False, part=None)
                | Q(manufacturer_part=None, part__isnull=False),
                name="offer_price_one_target",
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0, quantity__gt=0), name="offer_price_positive"
            ),
            models.UniqueConstraint(
                fields=["offer", "manufacturer_part", "quantity"], name="offer_mpn_once"
            ),
            models.UniqueConstraint(fields=["offer", "part", "quantity"], name="offer_part_once"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity}+: {self.price} {self.offer.currency}"


class Purchase(Record):
    """What was really paid for assembled boards of one PCB revision."""

    AUDIT_TYPE: ClassVar[str] = "purchase"

    revision = models.ForeignKey(PcbRevision, on_delete=models.PROTECT, related_name="purchases")
    supplier = models.CharField(max_length=150)  # the EMS
    reference = models.CharField(max_length=100, blank=True)  # the order number
    ordered_on = models.DateField(default=timezone.localdate)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])  # boards
    # For one assembled board, without one-time costs such as tooling.
    price = models.DecimalField(
        max_digits=14, decimal_places=4, validators=[MinValueValidator(Decimal("0.0001"))]
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-ordered_on", "-created_at"]

    def __str__(self) -> str:
        return f"{self.supplier} {self.reference or self.ordered_on} for {self.revision}"


class CostSettings(models.Model):
    """What people chose for all costs: one row, or none as long as nobody chose anything."""

    AUDIT_TYPE: ClassVar[str] = "cost_settings"

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)

    class Meta:
        verbose_name_plural = "cost settings"
        constraints = [models.CheckConstraint(condition=Q(id=1), name="cost_settings_have_one_row")]

    def __str__(self) -> str:
        return "Costs"


class ExchangeRate(models.Model):
    """How much of a currency one euro buys, as the European Central Bank publishes it."""

    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, primary_key=True)
    rate = models.DecimalField(
        max_digits=14, decimal_places=6, validators=[MinValueValidator(Decimal("0.000001"))]
    )
    published_on = models.DateField()

    class Meta:
        ordering = ["currency"]

    def __str__(self) -> str:
        return self.currency


class Provider(models.Model):
    """A distributor that can be asked for prices. The code for it is in `providers`."""

    AUDIT_TYPE: ClassVar[str] = "price_provider"

    code = models.SlugField(primary_key=True, max_length=30)
    name = models.CharField(max_length=100)
    enabled = models.BooleanField(default=False)
    cache_hours = models.PositiveIntegerField(  # 0 keeps nothing
        default=24, validators=[MaxValueValidator(8760)]
    )
    # How much it may be asked in a day or a month, see `quota`. Nothing: as much as people like.
    quota = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "price provider"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ProviderUsage(models.Model):
    """What a provider counted on one day: requests, or the parts in its answers."""

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE)
    day = models.DateField()
    used = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "day"], name="provider_usage_once_per_day")
        ]

    def __str__(self) -> str:
        return f"{self.provider} on {self.day}: {self.used}"


class CachedPrice(models.Model):
    """A provider's answer for one MPN. Deleted when it expires."""

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE)
    manufacturer_part = models.ForeignKey(ManufacturerPart, on_delete=models.CASCADE)
    offers = models.JSONField()
    fetched_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "manufacturer_part"], name="price_once_per_provider"
            )
        ]

    def __str__(self) -> str:
        return f"{self.provider}: {self.manufacturer_part}"
