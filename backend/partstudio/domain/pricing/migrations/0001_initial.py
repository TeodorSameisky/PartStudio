import django.core.validators
import django.db.models.deletion
import django.utils.timezone
import uuid
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("files", "0001_initial"),
        ("manufacturers", "0001_initial"),
        ("parts", "0001_initial"),
        ("products", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExchangeRate",
            fields=[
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
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "rate",
                    models.DecimalField(
                        decimal_places=6,
                        max_digits=14,
                        validators=[
                            django.core.validators.MinValueValidator(
                                Decimal("0.000001")
                            )
                        ],
                    ),
                ),
                ("published_on", models.DateField()),
            ],
            options={
                "ordering": ["currency"],
            },
        ),
        migrations.CreateModel(
            name="Provider",
            fields=[
                (
                    "code",
                    models.SlugField(max_length=30, primary_key=True, serialize=False),
                ),
                ("name", models.CharField(max_length=100)),
                ("enabled", models.BooleanField(default=False)),
                (
                    "cache_hours",
                    models.PositiveIntegerField(
                        default=24,
                        validators=[django.core.validators.MaxValueValidator(8760)],
                    ),
                ),
            ],
            options={
                "verbose_name": "price provider",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="Offer",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("offer", "Offer from a manufacturer or distributor"),
                            ("ems", "EMS price"),
                        ],
                        default="offer",
                        max_length=10,
                    ),
                ),
                ("supplier", models.CharField(max_length=150)),
                (
                    "supplier_key",
                    models.CharField(db_index=True, editable=False, max_length=150),
                ),
                ("reference", models.CharField(blank=True, max_length=100)),
                (
                    "offered_on",
                    models.DateField(default=django.utils.timezone.localdate),
                ),
                ("valid_until", models.DateField(blank=True, null=True)),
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
                ("file_name", models.CharField(blank=True, max_length=200)),
                ("skipped", models.JSONField(blank=True, default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("removed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "file",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="files.storedfile",
                    ),
                ),
            ],
            options={
                "ordering": ["-offered_on", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="Purchase",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("supplier", models.CharField(max_length=150)),
                ("reference", models.CharField(blank=True, max_length=100)),
                (
                    "ordered_on",
                    models.DateField(default=django.utils.timezone.localdate),
                ),
                (
                    "quantity",
                    models.PositiveIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)]
                    ),
                ),
                (
                    "price",
                    models.DecimalField(
                        decimal_places=4,
                        max_digits=14,
                        validators=[
                            django.core.validators.MinValueValidator(Decimal("0.0001"))
                        ],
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("removed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="purchases",
                        to="products.pcbrevision",
                    ),
                ),
            ],
            options={
                "ordering": ["-ordered_on", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="OfferPrice",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "quantity",
                    models.PositiveIntegerField(
                        validators=[django.core.validators.MinValueValidator(1)]
                    ),
                ),
                ("price", models.DecimalField(decimal_places=8, max_digits=18)),
                (
                    "manufacturer_part",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="offered",
                        to="manufacturers.manufacturerpart",
                    ),
                ),
                (
                    "offer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="prices",
                        to="pricing.offer",
                    ),
                ),
                (
                    "part",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="offered",
                        to="parts.part",
                    ),
                ),
            ],
            options={
                "ordering": ["quantity"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("manufacturer_part__isnull", False), ("part", None)
                            ),
                            models.Q(
                                ("manufacturer_part", None), ("part__isnull", False)
                            ),
                            _connector="OR",
                        ),
                        name="offer_price_one_target",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("price__gt", 0), ("quantity__gt", 0)),
                        name="offer_price_positive",
                    ),
                    models.UniqueConstraint(
                        fields=("offer", "manufacturer_part", "quantity"),
                        name="offer_mpn_once",
                    ),
                    models.UniqueConstraint(
                        fields=("offer", "part", "quantity"), name="offer_part_once"
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="CachedPrice",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("offers", models.JSONField()),
                ("fetched_at", models.DateTimeField()),
                (
                    "manufacturer_part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="manufacturers.manufacturerpart",
                    ),
                ),
                (
                    "provider",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to="pricing.provider",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("provider", "manufacturer_part"),
                        name="price_once_per_provider",
                    )
                ],
            },
        ),
    ]
