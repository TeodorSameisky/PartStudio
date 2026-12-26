from django.apps import AppConfig


class PricingConfig(AppConfig):
    name = "partstudio.domain.pricing"
    label = "pricing"

    def ready(self) -> None:
        from partstudio.domain.pricing import distributors  # noqa: F401  # connects its receiver
        from partstudio.platform.audit.vocabulary import describe

        describe(
            "pricing",
            "Offers, purchases and prices",
            types={"offer", "purchase", "cost_settings", "price_provider", "exchange_rate"},
            actions={
                "offer.added": "Offer added",
                "offer.imported": "Price list imported",
                "offer.removed": "Offer removed",
                "purchase.added": "Purchase added",
                "purchase.removed": "Purchase removed",
                "cost_settings.changed": "Settings changed",
                "price_provider.changed": "Price provider changed",
                # In the first version people entered the rates.
                "exchange_rate.changed": "Exchange rate changed",
            },
        )
