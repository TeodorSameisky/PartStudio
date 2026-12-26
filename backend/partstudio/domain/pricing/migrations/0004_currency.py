from django.conf import settings
from django.db import migrations, models
from django.db.models import F


def against_the_euro(apps, schema_editor):
    """The rates said what one unit of COST_CURRENCY buys. From now on they say it for a euro."""
    ExchangeRate = apps.get_model("pricing", "ExchangeRate")
    company = settings.COST_CURRENCY
    if company == "EUR":
        return
    euro = ExchangeRate.objects.filter(currency="EUR").first()
    if euro is None:
        ExchangeRate.objects.all().delete()  # of no use. The worker gets new ones.
        return
    ExchangeRate.objects.update(rate=F("rate") / euro.rate)
    ExchangeRate.objects.update_or_create(
        currency=company, defaults={"rate": 1 / euro.rate, "published_on": euro.published_on}
    )
    euro.delete()


class Migration(migrations.Migration):
    dependencies = [("pricing", "0003_providers")]
    operations = [
        migrations.CreateModel(
            name="CostSettings",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "currency",
                    models.CharField(
                        choices=[
                            ("EUR", "EUR"),
                            ("USD", "USD"),
                            ("GBP", "GBP"),
                            ("CHF", "CHF"),
                            ("CNY", "CNY"),
                            ("JPY", "JPY"),
                        ],
                        max_length=3,
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "cost settings",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("id", 1)), name="cost_settings_have_one_row"
                    )
                ],
            },
        ),
        migrations.RunPython(against_the_euro, migrations.RunPython.noop),
    ]
