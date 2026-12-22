from django.db import migrations

GRANTS = {
    "Engineer": ["cost.view", "cost.edit"],
    "Librarian": ["cost.view", "cost.edit"],
    "Approver": ["cost.view"],
    "Administrator": ["cost.view"],
}


def grant(apps, schema_editor):
    """The starting roles get cost privileges, unless they were renamed or removed."""
    RolePrivilege = apps.get_model("accounts", "RolePrivilege")
    for role in apps.get_model("accounts", "Role").objects.filter(name__in=GRANTS):
        for privilege in GRANTS[role.name]:
            RolePrivilege.objects.get_or_create(role=role, privilege=privilege)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0008_costs")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
