from django.db import migrations

PROVIDERS = [("digikey", "DigiKey"), ("mouser", "Mouser"), ("nexar", "Octopart (Nexar)")]


def create(apps, schema_editor):
    Provider = apps.get_model("prices", "Provider")
    for code, name in PROVIDERS:
        Provider.objects.create(code=code, name=name)


class Migration(migrations.Migration):
    dependencies = [("prices", "0002_initial")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
