from django.db import migrations


def grant(apps, schema_editor):
    """Administrators configure price providers, unless the role was renamed or removed."""
    role = apps.get_model("accounts", "Role").objects.filter(name="Administrator").first()
    if role:
        apps.get_model("accounts", "RolePrivilege").objects.get_or_create(
            role=role, privilege="price.manage"
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_alter_roleprivilege_privilege")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
