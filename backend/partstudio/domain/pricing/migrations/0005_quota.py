import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def usual_quota(apps, schema_editor):
    """Octopart gets none, because its quota depends on the plan."""
    Provider = apps.get_model("pricing", "Provider")
    Provider.objects.filter(code__in=["digikey", "mouser", "farnell"]).update(quota=1000)


class Migration(migrations.Migration):
    dependencies = [("pricing", "0004_currency")]
    operations = [
        migrations.AddField(
            model_name="provider",
            name="quota",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(1)],
            ),
        ),
        migrations.CreateModel(
            name="ProviderUsage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("day", models.DateField()),
                ("used", models.PositiveIntegerField()),
                (
                    "provider",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, to="pricing.provider"
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("provider", "day"), name="provider_usage_once_per_day"
                    )
                ],
            },
        ),
        migrations.RunPython(usual_quota, migrations.RunPython.noop),
    ]
