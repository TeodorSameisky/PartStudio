from django.db import migrations

from sources.names import maker_key


def renew(apps, schema_editor):
    """Compare names without company forms and accents.

    Two manufacturers that turn out to be the same keep their old keys. People merge them.
    """
    Name = apps.get_model("sources", "ManufacturerName")
    names = list(Name.objects.order_by("name"))
    owners = {}
    for entry in names:
        owners.setdefault(maker_key(entry.name), set()).add(entry.manufacturer_id)
    taken = {entry.key for entry in names}
    for entry in names:
        key = maker_key(entry.name)
        if key != entry.key and key not in taken and len(owners[key]) == 1:
            taken.add(key)
            entry.key = key
            entry.save(update_fields=["key"])


class Migration(migrations.Migration):
    dependencies = [("sources", "0005_mpn_approval")]
    operations = [migrations.RunPython(renew, migrations.RunPython.noop)]
