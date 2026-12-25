from django.db import migrations

# The code of each connection is in domain/pricing/providers. All start turned off.
PROVIDERS = [
    ("digikey", "DigiKey", 24),
    ("mouser", "Mouser", 0),
    ("farnell", "Farnell", 0),
    ("nexar", "Octopart", 24),
]


def create_providers(apps, schema_editor):
    Provider = apps.get_model("pricing", "Provider")
    for code, name, hours in PROVIDERS:
        Provider.objects.create(code=code, name=name, cache_hours=hours)


class Migration(migrations.Migration):
    dependencies = [("pricing", "0002_protection")]
    operations = [migrations.RunPython(create_providers, migrations.RunPython.noop)]
