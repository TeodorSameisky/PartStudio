from django.db import migrations


def allow(apps, schema_editor):
    """Prices stay hidden from AI clients until an administrator allows them."""
    AllowedPrivilege = apps.get_model("connections", "AllowedPrivilege")
    for privilege in ("part.view", "product.view"):
        AllowedPrivilege.objects.get_or_create(privilege=privilege)


class Migration(migrations.Migration):
    dependencies = [("connections", "0001_initial")]
    operations = [migrations.RunPython(allow, migrations.RunPython.noop)]
