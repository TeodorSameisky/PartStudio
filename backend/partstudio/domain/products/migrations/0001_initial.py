import django.core.validators
import django.db.models.deletion
import django.db.models.functions.text
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("files", "0001_initial"),
        ("parts", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Pcb",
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
                ("name", models.CharField(max_length=80)),
                ("description", models.CharField(blank=True, max_length=300)),
                (
                    "repository_url",
                    models.URLField(
                        blank=True,
                        max_length=500,
                        validators=[
                            django.core.validators.URLValidator(
                                schemes=["http", "https"]
                            )
                        ],
                    ),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "picture",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="files.picture",
                    ),
                ),
            ],
            options={
                "verbose_name": "PCB",
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="PcbRevision",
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
                ("name", models.CharField(max_length=20)),
                ("notes", models.TextField(blank=True)),
                ("repository_ref", models.CharField(blank=True, max_length=100)),
                ("bom_name", models.CharField(blank=True, max_length=200)),
                ("not_fitted", models.PositiveIntegerField(default=0)),
                (
                    "bom_file",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="files.storedfile",
                    ),
                ),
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
                    "pcb",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="revisions",
                        to="products.pcb",
                    ),
                ),
            ],
            options={
                "verbose_name": "PCB revision",
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="PcbFile",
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
                            ("fabrication", "PCB fabrication"),
                            ("placement", "Pick and place"),
                            ("assembly", "Assembly"),
                            ("test", "Test"),
                            ("other", "Other"),
                        ],
                        max_length=20,
                    ),
                ),
                ("name", models.CharField(max_length=200)),
                (
                    "file",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="files.storedfile",
                    ),
                ),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="files",
                        to="products.pcbrevision",
                    ),
                ),
            ],
            options={
                "verbose_name": "file",
                "ordering": ["kind", "name"],
            },
        ),
        migrations.AddField(
            model_name="pcb",
            name="current",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="products.pcbrevision",
            ),
        ),
        migrations.CreateModel(
            name="BomLine",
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
                ("kpn", models.CharField(blank=True, db_index=True, max_length=60)),
                ("quantity", models.DecimalField(decimal_places=4, max_digits=16)),
                ("designators", models.TextField(blank=True)),
                ("description", models.CharField(blank=True, max_length=300)),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="lines",
                        to="products.pcbrevision",
                    ),
                ),
            ],
            options={
                "ordering": ["pk"],
            },
        ),
        migrations.CreateModel(
            name="BomDownload",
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
                ("name", models.CharField(max_length=255)),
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
                    "file",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="files.storedfile",
                    ),
                ),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="downloads",
                        to="products.pcbrevision",
                    ),
                ),
            ],
            options={
                "verbose_name": "downloaded BOM",
                "ordering": ["-at"],
            },
        ),
        migrations.CreateModel(
            name="Product",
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
                ("name", models.CharField(max_length=80)),
                (
                    "lifecycle",
                    models.CharField(
                        choices=[
                            ("development", "In development"),
                            ("active", "Active"),
                            ("nrnd", "Not recommended for new designs"),
                            ("last_buy", "Last time buy"),
                            ("discontinued", "Discontinued"),
                        ],
                        default="development",
                        max_length=12,
                    ),
                ),
                ("description", models.CharField(blank=True, max_length=300)),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "picture",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="files.picture",
                    ),
                ),
            ],
            options={
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ProductPart",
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
                    "quantity",
                    models.DecimalField(decimal_places=4, default=1, max_digits=10),
                ),
                (
                    "part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="in_products",
                        to="parts.part",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parts",
                        to="products.product",
                    ),
                ),
            ],
            options={
                "verbose_name": "part of a product",
                "ordering": ["part__kpn_order"],
            },
        ),
        migrations.CreateModel(
            name="ProductPcb",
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
                    "quantity",
                    models.PositiveSmallIntegerField(
                        default=1,
                        validators=[django.core.validators.MinValueValidator(1)],
                    ),
                ),
                (
                    "pcb",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="uses",
                        to="products.pcb",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="pcbs",
                        to="products.product",
                    ),
                ),
            ],
            options={
                "verbose_name": "PCB of a product",
                "ordering": ["pcb__name"],
            },
        ),
        migrations.CreateModel(
            name="Tag",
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
                ("name", models.CharField(max_length=80)),
            ],
            options={
                "ordering": ["name"],
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.text.Lower("name"),
                        name="tag_name_once",
                    )
                ],
            },
        ),
        migrations.AddField(
            model_name="product",
            name="tags",
            field=models.ManyToManyField(
                blank=True, related_name="products", to="products.tag"
            ),
        ),
        migrations.AddIndex(
            model_name="pcbrevision",
            index=models.Index(fields=["state"], name="pcb_revision_state"),
        ),
        migrations.AddConstraint(
            model_name="pcbrevision",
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
                name="pcbrevision_decided",
            ),
        ),
        migrations.AddConstraint(
            model_name="pcbrevision",
            constraint=models.UniqueConstraint(
                models.F("pcb"),
                django.db.models.functions.text.Lower("name"),
                condition=models.Q(("state", "discarded"), _negated=True),
                name="pcb_revision_once",
                violation_error_message="This PCB already has a revision with this name.",
            ),
        ),
        migrations.AddConstraint(
            model_name="pcbfile",
            constraint=models.UniqueConstraint(
                models.F("revision"),
                django.db.models.functions.text.Lower("name"),
                name="pcb_file_once",
                violation_error_message="A file with this name exists already. Remove it first.",
            ),
        ),
        migrations.AddConstraint(
            model_name="pcb",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("name"),
                name="pcb_name_once",
                violation_error_message="There is already a PCB with this name.",
            ),
        ),
        migrations.AddConstraint(
            model_name="bomline",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kpn", ""), _negated=True),
                fields=("revision", "kpn"),
                name="bom_kpn_once",
            ),
        ),
        migrations.AddConstraint(
            model_name="bomline",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity__gt", 0)), name="bom_quantity"
            ),
        ),
        migrations.AddConstraint(
            model_name="productpart",
            constraint=models.UniqueConstraint(
                fields=("product", "part"), name="product_part_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="productpart",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity__gt", 0)),
                name="product_part_quantity",
                violation_error_message="Enter a quantity above 0.",
            ),
        ),
        migrations.AddConstraint(
            model_name="productpcb",
            constraint=models.UniqueConstraint(
                fields=("product", "pcb"), name="product_pcb_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="productpcb",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity__gt", 0)), name="product_pcb_quantity"
            ),
        ),
        migrations.AddConstraint(
            model_name="product",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("name"),
                name="product_name_once",
                violation_error_message="There is already a product with this name.",
            ),
        ),
    ]
