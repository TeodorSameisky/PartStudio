from django.conf import settings
from django.db import migrations, models

EDITS = [
    "pcb.revision_started",
    "pcb.revision_changed",
    "pcb.bom_uploaded",
    "pcb.file_added",
    "pcb.file_removed",
]


def from_the_log(apps, schema_editor):
    """Who worked on the revisions that are still open."""
    events = apps.get_model("audit", "AuditEvent").objects.exclude(actor=None)
    for revision in apps.get_model("products", "PcbRevision").objects.exclude(state="released"):
        found = events.filter(
            entity_type="products.pcbrevision", entity_id=str(revision.pk), action__in=EDITS
        )
        revision.editors.add(*found.order_by().values_list("actor", flat=True).distinct())


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0003_reason"),
        ("products", "0010_product_lifecycle"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(
            model_name="pcbrevision",
            name="editors",
            field=models.ManyToManyField(related_name="+", to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunPython(from_the_log, migrations.RunPython.noop),
    ]
