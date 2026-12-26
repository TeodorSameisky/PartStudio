import django.contrib.postgres.indexes
import django.db.models.deletion
import django.db.models.functions.text
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("files", "0001_initial"),
        ("parts", "0003_first_organisation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CadRevision",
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
                (
                    "tool",
                    models.CharField(
                        choices=[("kicad", "KiCad")], default="kicad", max_length=10
                    ),
                ),
                ("change_reason", models.CharField(blank=True, max_length=300)),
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
                    "part",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="parts.part",
                    ),
                ),
            ],
            options={
                "verbose_name": "change of CAD data",
                "ordering": ["-created_at"],
            },
        ),
        migrations.CreateModel(
            name="ItemVersion",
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
                ("number", models.PositiveIntegerField()),
                ("file_name", models.CharField(max_length=255)),
                ("fingerprint", models.CharField(max_length=64)),
                ("facts", models.JSONField()),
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
                        related_name="versions",
                        to="cad.cadrevision",
                    ),
                ),
            ],
            options={
                "verbose_name": "version",
                "ordering": ["-number"],
            },
        ),
        migrations.CreateModel(
            name="LibraryItem",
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
                    "tool",
                    models.CharField(
                        choices=[("kicad", "KiCad")], default="kicad", max_length=10
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[("symbol", "Symbol"), ("footprint", "Footprint")],
                        max_length=10,
                    ),
                ),
                ("name", models.CharField(max_length=100)),
                (
                    "current",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="+",
                        to="cad.itemversion",
                    ),
                ),
                (
                    "shown",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="+",
                        to="cad.itemversion",
                    ),
                ),
            ],
            options={
                "verbose_name": "symbol or footprint",
                "ordering": [django.db.models.functions.text.Lower("name")],
            },
        ),
        migrations.AddField(
            model_name="itemversion",
            name="item",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="versions",
                to="cad.libraryitem",
            ),
        ),
        migrations.CreateModel(
            name="Assignment",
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
                ("value", models.CharField(blank=True, max_length=100)),
                (
                    "part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="parts.part",
                    ),
                ),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="assignments",
                        to="cad.cadrevision",
                    ),
                ),
                (
                    "footprint",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="as_footprint",
                        to="cad.libraryitem",
                    ),
                ),
                (
                    "symbol",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="as_symbol",
                        to="cad.libraryitem",
                    ),
                ),
            ],
            options={
                "verbose_name": "assignment",
                "ordering": ["part__kpn_order"],
            },
        ),
        migrations.CreateModel(
            name="ModelView",
            fields=[
                (
                    "source",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="+",
                        serialize=False,
                        to="files.storedfile",
                    ),
                ),
                ("drawing", models.PositiveSmallIntegerField()),
                ("size", models.JSONField(null=True)),
                ("problem", models.CharField(blank=True, max_length=300)),
                ("made_at", models.DateTimeField(auto_now=True)),
                (
                    "file",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="files.storedfile",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="Package",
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
                    "tool",
                    models.CharField(
                        choices=[("kicad", "KiCad")], default="kicad", max_length=10
                    ),
                ),
                ("version", models.CharField(max_length=20)),
                ("made_at", models.DateTimeField()),
                ("contents", models.CharField(max_length=64)),
                ("symbols", models.PositiveIntegerField()),
                ("footprints", models.PositiveIntegerField()),
                ("sha256", models.CharField(max_length=64)),
                ("size", models.PositiveBigIntegerField()),
                ("installed_size", models.PositiveBigIntegerField()),
            ],
            options={
                "ordering": ["-pk"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tool", "version"), name="package_once"
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="PartCad",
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
                    "tool",
                    models.CharField(
                        choices=[("kicad", "KiCad")], default="kicad", max_length=10
                    ),
                ),
                (
                    "current",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="valid_for",
                        to="cad.assignment",
                    ),
                ),
                (
                    "part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="parts.part",
                    ),
                ),
            ],
            options={
                "verbose_name": "CAD data",
            },
        ),
        migrations.AddIndex(
            model_name="cadrevision",
            index=models.Index(fields=["state"], name="cad_revision_state"),
        ),
        migrations.AddConstraint(
            model_name="cadrevision",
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
                name="cadrevision_decided",
            ),
        ),
        migrations.AddConstraint(
            model_name="cadrevision",
            constraint=models.UniqueConstraint(
                condition=models.Q(("state__in", ["draft", "in_review"])),
                fields=("part", "tool"),
                name="cad_one_open_revision",
            ),
        ),
        migrations.AddConstraint(
            model_name="cadrevision",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("part__isnull", False),
                    models.Q(("change_reason", ""), _negated=True),
                    _connector="OR",
                ),
                name="cad_revision_named",
                violation_error_message="Say what is new.",
            ),
        ),
        migrations.AddIndex(
            model_name="libraryitem",
            index=django.contrib.postgres.indexes.GinIndex(
                django.contrib.postgres.indexes.OpClass(
                    django.db.models.functions.text.Upper("name"), name="gin_trgm_ops"
                ),
                name="library_item_words",
            ),
        ),
        migrations.AddConstraint(
            model_name="libraryitem",
            constraint=models.UniqueConstraint(
                models.F("tool"),
                models.F("kind"),
                django.db.models.functions.text.Lower("name"),
                name="library_item_once",
                violation_error_message="The library already has one with this name.",
            ),
        ),
        migrations.AddConstraint(
            model_name="libraryitem",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("current", None), ("shown", models.F("current")), _connector="OR"
                ),
                name="library_item_shows_approved",
            ),
        ),
        migrations.AddIndex(
            model_name="itemversion",
            index=models.Index(fields=["fingerprint"], name="item_version_fingerprint"),
        ),
        migrations.AddConstraint(
            model_name="itemversion",
            constraint=models.UniqueConstraint(
                fields=("item", "number"), name="item_version_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="itemversion",
            constraint=models.UniqueConstraint(
                fields=("revision", "item"), name="item_once_per_revision"
            ),
        ),
        migrations.AddConstraint(
            model_name="assignment",
            constraint=models.UniqueConstraint(
                fields=("revision", "part"), name="part_once_per_cad_revision"
            ),
        ),
        migrations.AddConstraint(
            model_name="partcad",
            constraint=models.UniqueConstraint(
                fields=("part", "tool"), name="part_cad_once"
            ),
        ),
    ]
