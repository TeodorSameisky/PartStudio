from django.db import migrations, models

# Immutable, because it only depends on its arguments. It names the fields that differ and their
# values. Events that hold a copy of the content instead of a change are left out.
FUNCTION = """
CREATE FUNCTION audit_searchable(
    entity_label text, actor_label text, reason text, action text, old jsonb, new jsonb
) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT concat_ws(E'\\n', entity_label, actor_label, reason, (
        SELECT string_agg(
            concat_ws(' ', replace(name, '_', ' '), was.fields ->> name, now.fields ->> name), ' '
        )
        FROM (SELECT coalesce(old, '{}') AS fields) AS was,
             (SELECT coalesce(new, '{}') AS fields) AS now,
             jsonb_object_keys(was.fields || now.fields) AS name
        WHERE NOT (
            old IS NULL AND action IN ('revision.started', 'revision.approved', 'pcb.released')
        ) AND coalesce(was.fields ->> name, '') <> coalesce(now.fields ->> name, '')
    ))
$$;
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0003_reason")]
    operations = [
        migrations.RunSQL(
            FUNCTION, "DROP FUNCTION audit_searchable(text, text, text, text, jsonb, jsonb)"
        ),
        migrations.AddField(
            model_name="auditevent",
            name="searchable",
            field=models.GeneratedField(
                expression=models.Func(
                    *("entity_label", "actor_label", "reason", "action", "before", "after"),
                    function="audit_searchable",
                ),
                output_field=models.TextField(),
                db_persist=True,
            ),
        ),
    ]
