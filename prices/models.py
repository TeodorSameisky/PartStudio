from django.core.validators import MaxValueValidator
from django.db import models


class Provider(models.Model):
    """A distributor that can be asked for prices. The code for it is in providers.py."""

    code = models.SlugField(primary_key=True, max_length=30)
    name = models.CharField(max_length=100)
    enabled = models.BooleanField(default=False, help_text="Ask this provider for prices.")
    cache_hours = models.PositiveIntegerField(
        "Keep prices for (hours)",
        default=24,
        validators=[MaxValueValidator(8760)],
        help_text="168 hours is one week. 0 keeps nothing. Check what the provider's terms allow.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CachedPrice(models.Model):
    """A provider's answer for one MPN. Temporary: deleted when it expires."""

    provider = models.ForeignKey(Provider, on_delete=models.CASCADE)
    manufacturer_part = models.ForeignKey("sources.ManufacturerPart", on_delete=models.CASCADE)
    offers = models.JSONField()
    fetched_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "manufacturer_part"], name="price_once_per_provider"
            )
        ]

    def __str__(self):
        return f"{self.provider}: {self.manufacturer_part}"
