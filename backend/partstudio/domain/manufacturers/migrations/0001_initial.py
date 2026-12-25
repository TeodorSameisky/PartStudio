import django.contrib.postgres.indexes
import django.db.models.deletion
import django.db.models.functions.text
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("audit", "0002_protection"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Manufacturer",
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
                ("name", models.CharField(max_length=150, unique=True)),
            ],
            options={
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ManufacturerPart",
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
                    "state",
                    models.CharField(
                        choices=[
                            ("draft", "Draft"),
                            ("in_review", "In review"),
                            ("approved", "Approved"),
                            ("rejected", "Rejected"),
                            ("discarded", "Discarded"),
                        ],
                        default="draft",
                        max_length=10,
                    ),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decision_note", models.TextField(blank=True)),
                ("mpn", models.CharField(max_length=100, verbose_name="MPN")),
                ("key", models.CharField(editable=False, max_length=100)),
                ("description", models.CharField(blank=True, max_length=200)),
                (
                    "datasheet_url",
                    models.URLField(
                        blank=True, max_length=500, verbose_name="datasheet link"
                    ),
                ),
                (
                    "rohs",
                    models.CharField(
                        choices=[
                            ("unknown", "Unknown"),
                            ("compliant", "Compliant"),
                            ("exemption", "Compliant with exemption"),
                            ("not_compliant", "Not compliant"),
                        ],
                        default="unknown",
                        max_length=15,
                        verbose_name="RoHS",
                    ),
                ),
                ("custom_made", models.BooleanField(default=False)),
                ("notes", models.TextField(blank=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("unknown", "Unknown"),
                            ("preliminary", "Preliminary"),
                            ("active", "Active"),
                            ("nrnd", "Not recommended for new designs"),
                            ("last_buy", "Last time buy"),
                            ("obsolete", "Obsolete"),
                        ],
                        default="unknown",
                        max_length=12,
                    ),
                ),
                ("last_buy_date", models.DateField(blank=True, null=True)),
                ("checked_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "manufacturer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parts",
                        to="manufacturers.manufacturer",
                    ),
                ),
            ],
            options={
                "verbose_name": "MPN",
                "ordering": ["mpn", "manufacturer__name"],
            },
        ),
        migrations.CreateModel(
            name="StatusRecord",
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
                    "status",
                    models.CharField(
                        choices=[
                            ("unknown", "Unknown"),
                            ("preliminary", "Preliminary"),
                            ("active", "Active"),
                            ("nrnd", "Not recommended for new designs"),
                            ("last_buy", "Last time buy"),
                            ("obsolete", "Obsolete"),
                        ],
                        max_length=12,
                    ),
                ),
                ("last_buy_date", models.DateField(blank=True, null=True)),
                ("source", models.CharField(max_length=300)),
                ("at", models.DateTimeField(auto_now_add=True)),
                (
                    "by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "manufacturer_part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="status_history",
                        to="manufacturers.manufacturerpart",
                    ),
                ),
            ],
            options={
                "ordering": ["-at"],
            },
        ),
        migrations.CreateModel(
            name="ManufacturerName",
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
                ("name", models.CharField(max_length=150)),
                ("key", models.CharField(max_length=150, unique=True)),
                (
                    "manufacturer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="names",
                        to="manufacturers.manufacturer",
                    ),
                ),
            ],
            options={
                "ordering": ["name"],
                "indexes": [
                    django.contrib.postgres.indexes.GinIndex(
                        django.contrib.postgres.indexes.OpClass(
                            django.db.models.functions.text.Upper("name"),
                            name="gin_trgm_ops",
                        ),
                        name="maker_name_words",
                    )
                ],
            },
        ),
        migrations.AddIndex(
            model_name="manufacturerpart",
            index=models.Index(fields=["key"], name="mpn_key"),
        ),
        migrations.AddIndex(
            model_name="manufacturerpart",
            index=models.Index(fields=["state"], name="mpn_state"),
        ),
        migrations.AddIndex(
            model_name="manufacturerpart",
            index=django.contrib.postgres.indexes.GinIndex(
                django.contrib.postgres.indexes.OpClass("key", name="gin_trgm_ops"),
                name="mpn_key_words",
            ),
        ),
        migrations.AddIndex(
            model_name="manufacturerpart",
            index=django.contrib.postgres.indexes.GinIndex(
                django.contrib.postgres.indexes.OpClass(
                    django.db.models.functions.text.Upper("description"),
                    name="gin_trgm_ops",
                ),
                name="mpn_words",
            ),
        ),
        migrations.AddConstraint(
            model_name="manufacturerpart",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("decided_at", None), ("state__in", ["draft", "in_review"])
                    ),
                    models.Q(
                        ("decided_at__isnull", False),
                        ("state__in", ["approved", "rejected", "discarded"]),
                    ),
                    _connector="OR",
                ),
                name="manufacturerpart_decided",
            ),
        ),
        migrations.AddConstraint(
            model_name="manufacturerpart",
            constraint=models.UniqueConstraint(
                fields=("manufacturer", "mpn"), name="mpn_once_per_maker"
            ),
        ),
    ]
