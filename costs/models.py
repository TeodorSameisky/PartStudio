"""Prices that people received, as opposed to the temporary distributor prices."""

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from files.models import StoredFile


class Currency(models.TextChoices):
    EUR = "EUR", "EUR"
    USD = "USD", "USD"
    GBP = "GBP", "GBP"
    CHF = "CHF", "CHF"
    CNY = "CNY", "CNY"
    JPY = "JPY", "JPY"


class Quote(models.Model):
    """An offer for one MPN or KPN, or a price list with many. Never edited, only replaced."""

    class Kind(models.TextChoices):
        OFFER = "offer", "Offer from a manufacturer or distributor"
        EMS = "ems", "EMS price"

    SHORT = {Kind.OFFER: "Offer", Kind.EMS: "EMS"}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField("source", max_length=10, choices=Kind.choices, default=Kind.OFFER)
    supplier = models.CharField(max_length=150)
    supplier_key = models.CharField(max_length=150, editable=False, db_index=True)
    reference = models.CharField("offer number", max_length=100, blank=True)
    quoted_on = models.DateField("date of the offer", default=timezone.localdate)
    valid_until = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.EUR)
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
        ordering = ["-quoted_on", "-created_at"]

    def __str__(self):
        return f"{self.supplier} {self.reference or self.quoted_on}"

    @property
    def short_kind(self):
        return self.SHORT[self.kind]

    @property
    def expired(self):
        return bool(self.valid_until and self.valid_until < timezone.localdate())


class QuotePrice(models.Model):
    """The price of one piece when buying at least this quantity."""

    quote = models.ForeignKey(Quote, on_delete=models.PROTECT, related_name="prices")
    manufacturer_part = models.ForeignKey(
        "sources.ManufacturerPart",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="quoted",
    )
    part = models.ForeignKey(
        "parts.Part", null=True, blank=True, on_delete=models.PROTECT, related_name="quoted"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(max_digits=18, decimal_places=8)

    class Meta:
        ordering = ["quantity"]
        constraints = [
            models.CheckConstraint(
                condition=Q(manufacturer_part__isnull=False, part=None)
                | Q(manufacturer_part=None, part__isnull=False),
                name="quote_price_one_target",
            ),
            models.CheckConstraint(
                condition=Q(price__gt=0, quantity__gt=0), name="quote_price_positive"
            ),
            models.UniqueConstraint(
                fields=["quote", "manufacturer_part", "quantity"], name="quote_mpn_once"
            ),
            models.UniqueConstraint(fields=["quote", "part", "quantity"], name="quote_part_once"),
        ]

    def __str__(self):
        return f"{self.quantity}+: {self.shown} {self.quote.currency}"

    @property
    def shown(self):
        return format(self.price.normalize(), "f")


class ExchangeRate(models.Model):
    """How much of a currency one unit of the company's currency buys."""

    currency = models.CharField(max_length=3, choices=Currency.choices, primary_key=True)
    rate = models.DecimalField(
        max_digits=14, decimal_places=6, validators=[MinValueValidator(Decimal("0.000001"))]
    )
    published_on = models.DateField()

    class Meta:
        ordering = ["currency"]

    def __str__(self):
        return self.currency

    @property
    def shown(self):
        return format(self.rate.normalize(), "f")


class Purchase(models.Model):
    """What was really paid for assembled boards of one PCB revision."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(
        "products.PcbRevision", on_delete=models.PROTECT, related_name="purchases"
    )
    supplier = models.CharField("EMS", max_length=150)
    reference = models.CharField("order number", max_length=100, blank=True)
    ordered_on = models.DateField("date of the order", default=timezone.localdate)
    quantity = models.PositiveIntegerField("number of boards", validators=[MinValueValidator(1)])
    price = models.DecimalField(
        "price for one board",
        max_digits=14,
        decimal_places=4,
        validators=[MinValueValidator(Decimal("0.0001"))],
        help_text="Assembled, without one-time costs such as tooling.",
    )
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.EUR)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-ordered_on", "-created_at"]

    def __str__(self):
        return f"{self.supplier} {self.reference or self.ordered_on} for {self.revision}"
