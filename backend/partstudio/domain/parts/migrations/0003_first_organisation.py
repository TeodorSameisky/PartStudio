from django.db import migrations


def create_organisation(apps, schema_editor):
    """One to begin with. Administrators can rename it, number differently and add others."""
    Organisation = apps.get_model("parts", "Organisation")
    Organisation.objects.create(name="Main", pattern="{category}-###")


class Migration(migrations.Migration):
    dependencies = [("parts", "0002_protection")]
    operations = [migrations.RunPython(create_organisation, migrations.RunPython.noop)]
