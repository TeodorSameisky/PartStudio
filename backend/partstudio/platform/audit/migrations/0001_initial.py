import django.contrib.postgres.indexes
import django.contrib.postgres.operations
import django.db.models.deletion
import django.db.models.functions.text
import uuid
from django.conf import settings
from django.db import migrations, models


# Immutable, because it only depends on its arguments. It names the fields that differ and their
# values. Snapshots are left out, because they repeat everything that was approved.
SEARCHABLE = """
CREATE FUNCTION audit_searchable(
    entity_label text, actor_label text, reason text, old jsonb, new jsonb
) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT concat_ws(E'\\n', entity_label, actor_label, reason, (
        SELECT string_agg(
            concat_ws(' ', replace(name, '_', ' '), was.fields ->> name, now.fields ->> name), ' '
        )
        FROM (SELECT coalesce(old, '{}') AS fields) AS was,
             (SELECT coalesce(new, '{}') AS fields) AS now,
             jsonb_object_keys(was.fields || now.fields) AS name
        WHERE coalesce(was.fields ->> name, '') <> coalesce(now.fields ->> name, '')
    ))
$$;
"""


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        django.contrib.postgres.operations.TrigramExtension(),
        migrations.RunSQL(
            SEARCHABLE, "DROP FUNCTION audit_searchable(text, text, text, jsonb, jsonb)"
        ),
        migrations.CreateModel(
            name="AuditEvent",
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
                ("at", models.DateTimeField(auto_now_add=True)),
                ("actor_label", models.CharField(max_length=200)),
                ("action", models.CharField(max_length=100)),
                ("entity_type", models.CharField(max_length=40)),
                ("entity_id", models.CharField(max_length=100)),
                ("entity_label", models.CharField(max_length=300)),
                ("before", models.JSONField(null=True)),
                ("after", models.JSONField(null=True)),
                ("snapshot", models.JSONField(null=True)),
                ("reason", models.TextField(blank=True)),
                (
                    "searchable",
                    models.GeneratedField(
                        db_persist=True,
                        expression=models.Func(
                            "entity_label",
                            "actor_label",
                            "reason",
                            "before",
                            "after",
                            function="audit_searchable",
                        ),
                        output_field=models.TextField(),
                    ),
                ),
                (
                    "actor",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-at", "-id"],
                "indexes": [
                    models.Index(fields=["-at", "-id"], name="audit_newest"),
                    models.Index(
                        fields=["entity_type", "entity_id", "-at"], name="audit_entity"
                    ),
                    models.Index(fields=["actor", "-at"], name="audit_actor"),
                    django.contrib.postgres.indexes.GinIndex(
                        django.contrib.postgres.indexes.OpClass(
                            django.db.models.functions.text.Upper("searchable"),
                            name="gin_trgm_ops",
                        ),
                        name="audit_words",
                    ),
                ],
            },
        ),
    ]
