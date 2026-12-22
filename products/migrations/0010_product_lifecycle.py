from django.db import migrations, models

LIFECYCLE = [
    ("development", "In development"),
    ("active", "Active"),
    ("nrnd", "Not recommended for new designs"),
    ("last_buy", "Last time buy"),
    ("discontinued", "Discontinued"),
]


class Migration(migrations.Migration):
    """Products that exist already become active. New ones start in development."""

    dependencies = [
        ("products", "0009_product_part"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="lifecycle",
            field=models.CharField(choices=LIFECYCLE, default="active", max_length=12),
        ),
        migrations.AlterField(
            model_name="product",
            name="lifecycle",
            field=models.CharField(choices=LIFECYCLE, default="development", max_length=12),
        ),
    ]
