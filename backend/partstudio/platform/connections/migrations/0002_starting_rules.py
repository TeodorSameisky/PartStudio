from django.db import migrations


def allow(apps, schema_editor):
    """AI clients may read parts and products. Administrators can allow costs too."""
    AllowedPrivilege = apps.get_model("connections", "AllowedPrivilege")
    for privilege in ("part.view", "product.view"):
        AllowedPrivilege.objects.create(privilege=privilege)


class Migration(migrations.Migration):
    dependencies = [("connections", "0001_initial")]
    operations = [migrations.RunPython(allow, migrations.RunPython.noop)]
