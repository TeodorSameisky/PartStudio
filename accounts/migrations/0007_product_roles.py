from django.db import migrations

GRANTS = {
    "Viewer": ["product.view"],
    "Engineer": ["product.view", "product.download", "product.edit"],
    "Librarian": ["product.view", "product.download", "product.edit"],
    "Approver": ["product.view", "product.download", "product.release"],
    "Administrator": ["product.view"],
}


def grant(apps, schema_editor):
    """The starting roles get product privileges, unless they were renamed or removed."""
    RolePrivilege = apps.get_model("accounts", "RolePrivilege")
    for role in apps.get_model("accounts", "Role").objects.filter(name__in=GRANTS):
        for privilege in GRANTS[role.name]:
            RolePrivilege.objects.get_or_create(role=role, privilege=privilege)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_products")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
