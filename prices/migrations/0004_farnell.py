from django.db import migrations


def change(apps, schema_editor):
    Provider = apps.get_model("prices", "Provider")
    # The terms of Farnell and Mouser do not allow keeping prices without their consent.
    Provider.objects.get_or_create(code="farnell", defaults={"name": "Farnell", "cache_hours": 0})
    Provider.objects.filter(code="mouser", enabled=False, cache_hours=24).update(cache_hours=0)
    Provider.objects.filter(code="nexar", name="Octopart (Nexar)").update(name="Octopart")


class Migration(migrations.Migration):
    dependencies = [("prices", "0003_providers")]
    operations = [migrations.RunPython(change, migrations.RunPython.noop)]
