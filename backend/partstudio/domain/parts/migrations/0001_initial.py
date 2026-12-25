import django.contrib.postgres.indexes
import django.core.validators
import django.db.models.deletion
import django.db.models.functions.text
import partstudio.core.text
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("manufacturers", "0002_protection"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Category",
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
                    "code",
                    models.CharField(
                        max_length=4,
                        unique=True,
                        validators=[
                            django.core.validators.RegexValidator(
                                "^[0-9]{4}\\Z", "Use exactly four digits."
                            )
                        ],
                    ),
                ),
                ("name", models.CharField(max_length=100, unique=True)),
                ("description", models.CharField(blank=True, max_length=300)),
                ("active", models.BooleanField(default=True)),
            ],
            options={
                "verbose_name_plural": "categories",
                "ordering": ["code"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("code__regex", "^[0-9]{4}$")),
                        name="category_code",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="Organisation",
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
                ("name", models.CharField(max_length=100)),
                ("pattern", models.CharField(blank=True, max_length=40)),
                ("takes_existing", models.BooleanField(default=False)),
            ],
            options={
                "ordering": ["name"],
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.text.Lower("name"),
                        name="organisation_once",
                        violation_error_message="There is already an organisation with this name.",
                    ),
                    models.UniqueConstraint(
                        django.db.models.functions.text.Upper("pattern"),
                        condition=models.Q(("pattern", ""), _negated=True),
                        name="organisation_pattern_once",
                        violation_error_message="Another organisation already numbers its parts like this.",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="Parameter",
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
                ("name", models.CharField(max_length=60)),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("number", "Number"),
                            ("choice", "Choice from a list"),
                            ("text", "Text"),
                        ],
                        default="number",
                        max_length=10,
                    ),
                ),
                ("unit", models.CharField(blank=True, max_length=10)),
                ("choices", models.JSONField(blank=True, default=list)),
                ("required", models.BooleanField(default=False)),
                ("active", models.BooleanField(default=True)),
                ("position", models.PositiveIntegerField(default=1)),
                (
                    "category",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parameters",
                        to="parts.category",
                    ),
                ),
            ],
            options={
                "ordering": ["position", "name"],
            },
        ),
        migrations.CreateModel(
            name="Part",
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
                    "kpn",
                    models.CharField(max_length=60, unique=True, verbose_name="KPN"),
                ),
                (
                    "kpn_order",
                    models.GeneratedField(
                        db_persist=True,
                        expression=partstudio.core.text.NaturalOrder("kpn"),
                        output_field=models.TextField(db_collation="C"),
                    ),
                ),
                (
                    "origin",
                    models.CharField(
                        choices=[
                            ("automatic", "Issued by PartStudio"),
                            ("existing", "Entered by hand"),
                        ],
                        max_length=10,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("do_not_use", models.BooleanField(default=False)),
                ("do_not_use_reason", models.CharField(blank=True, max_length=300)),
                (
                    "category",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parts",
                        to="parts.category",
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
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="parts",
                        to="parts.organisation",
                    ),
                ),
                (
                    "replaced_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="replaces",
                        to="parts.part",
                    ),
                ),
            ],
            options={
                "ordering": ["kpn_order", "kpn"],
            },
        ),
        migrations.CreateModel(
            name="PartRevision",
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
                ("number", models.PositiveIntegerField()),
                ("description", models.CharField(max_length=200)),
                ("notes", models.TextField(blank=True)),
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
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="revisions",
                        to="parts.part",
                    ),
                ),
            ],
            options={
                "verbose_name": "part revision",
                "ordering": ["-number"],
            },
        ),
        migrations.AddField(
            model_name="part",
            name="current",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="parts.partrevision",
            ),
        ),
        migrations.AddField(
            model_name="part",
            name="shown",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="parts.partrevision",
            ),
        ),
        migrations.CreateModel(
            name="ParameterValue",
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
                ("text", models.CharField(max_length=200)),
                (
                    "number",
                    models.DecimalField(decimal_places=18, max_digits=36, null=True),
                ),
                (
                    "parameter",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="values",
                        to="parts.parameter",
                    ),
                ),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="values",
                        to="parts.partrevision",
                    ),
                ),
            ],
            options={
                "ordering": ["parameter__position", "parameter__name"],
            },
        ),
        migrations.CreateModel(
            name="MpnUse",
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
                ("restriction", models.CharField(blank=True, max_length=300)),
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
                    "manufacturer_part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="uses",
                        to="manufacturers.manufacturerpart",
                        verbose_name="MPN",
                    ),
                ),
                (
                    "part",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="uses",
                        to="parts.part",
                    ),
                ),
                (
                    "decided_with",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="uses",
                        to="parts.partrevision",
                    ),
                ),
            ],
            options={
                "verbose_name": "use of an MPN",
                "ordering": [
                    "manufacturer_part__manufacturer__name",
                    "manufacturer_part__mpn",
                ],
            },
        ),
        migrations.CreateModel(
            name="NumberReservation",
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
                ("pattern", models.CharField(max_length=40)),
                ("first", models.PositiveIntegerField()),
                ("last", models.PositiveIntegerField()),
                ("reason", models.CharField(max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("closed_at", models.DateTimeField(editable=False, null=True)),
                (
                    "category",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reservations",
                        to="parts.category",
                    ),
                ),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reservations",
                        to="parts.organisation",
                    ),
                ),
            ],
            options={
                "verbose_name": "reserved range",
                "ordering": ["category__code", "first"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("first__gte", 1), ("last__gte", models.F("first"))
                        ),
                        name="reservation_range",
                    )
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="parameter",
            constraint=models.UniqueConstraint(
                models.F("category"),
                django.db.models.functions.text.Lower("name"),
                name="parameter_name_once",
                violation_error_message="This category already has a parameter with this name.",
            ),
        ),
        migrations.AddIndex(
            model_name="partrevision",
            index=models.Index(fields=["state"], name="part_revision_state"),
        ),
        migrations.AddIndex(
            model_name="partrevision",
            index=django.contrib.postgres.indexes.GinIndex(
                django.contrib.postgres.indexes.OpClass(
                    django.db.models.functions.text.Upper("description"),
                    name="gin_trgm_ops",
                ),
                name="part_revision_words",
            ),
        ),
        migrations.AddConstraint(
            model_name="partrevision",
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
                name="partrevision_decided",
            ),
        ),
        migrations.AddConstraint(
            model_name="partrevision",
            constraint=models.UniqueConstraint(
                fields=("part", "number"), name="part_revision_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="partrevision",
            constraint=models.UniqueConstraint(
                condition=models.Q(("state__in", ["draft", "in_review"])),
                fields=("part",),
                name="part_one_open_revision",
            ),
        ),
        migrations.AddIndex(
            model_name="part",
            index=django.contrib.postgres.indexes.GinIndex(
                django.contrib.postgres.indexes.OpClass(
                    django.db.models.functions.text.Upper("kpn"), name="gin_trgm_ops"
                ),
                name="part_kpn_words",
            ),
        ),
        migrations.AddIndex(
            model_name="part",
            index=models.Index(fields=["kpn_order"], name="part_kpn_order"),
        ),
        migrations.AddConstraint(
            model_name="part",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Upper("kpn"),
                name="part_kpn_once",
                violation_error_message="This number differs only in capital letters from another.",
            ),
        ),
        migrations.AddConstraint(
            model_name="part",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("current", None), ("shown", models.F("current")), _connector="OR"
                ),
                name="part_shows_approved",
            ),
        ),
        migrations.AddConstraint(
            model_name="part",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("do_not_use", True), ("replaced_by", None), _connector="OR"
                ),
                name="part_replaced_not_used",
            ),
        ),
        migrations.AddConstraint(
            model_name="part",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("replaced_by", None),
                    models.Q(("replaced_by", models.F("id")), _negated=True),
                    _connector="OR",
                ),
                name="part_replaced_by_other",
            ),
        ),
        migrations.AddIndex(
            model_name="parametervalue",
            index=models.Index(fields=["parameter", "number"], name="value_number"),
        ),
        migrations.AddConstraint(
            model_name="parametervalue",
            constraint=models.UniqueConstraint(
                fields=("revision", "parameter"), name="value_once"
            ),
        ),
        migrations.AddIndex(
            model_name="mpnuse",
            index=models.Index(fields=["state"], name="mpn_use_state"),
        ),
        migrations.AddConstraint(
            model_name="mpnuse",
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
                name="mpnuse_decided",
            ),
        ),
        migrations.AddConstraint(
            model_name="mpnuse",
            constraint=models.UniqueConstraint(
                condition=models.Q(("state__in", ["draft", "in_review", "approved"])),
                fields=("part", "manufacturer_part"),
                name="mpn_once_per_part",
            ),
        ),
    ]
