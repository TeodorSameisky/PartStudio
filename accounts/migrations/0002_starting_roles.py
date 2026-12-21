from django.db import migrations

VIEW = ["part.view", "cad.view", "parity.view"]
ENGINEER = VIEW + ["cad.download", "part.draft", "part.submit", "cad.draft", "source.draft"]
LIBRARIAN = ENGINEER + ["parity.verify", "import.run", "export.run", "category.manage"]
ROLES = {
    "Viewer": ("Looks up parts.", VIEW),
    "Engineer": ("Prepares parts and CAD data for approval.", ENGINEER),
    "Librarian": ("Maintains the library and runs imports.", LIBRARIAN),
    "Approver": (
        "Approves parts, CAD data and manufacturers.",
        VIEW + ["cad.download", "part.approve", "cad.approve", "source.approve", "parity.verify"],
    ),
    "Administrator": (
        "Manages users, roles, numbering and the audit log.",
        VIEW + ["user.manage", "audit.view", "kpn.manage", "category.manage"],
    ),
}


def create(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    RolePrivilege = apps.get_model("accounts", "RolePrivilege")
    for name, (description, privileges) in ROLES.items():
        role = Role.objects.create(name=name, description=description)
        RolePrivilege.objects.bulk_create(
            [RolePrivilege(role=role, privilege=privilege) for privilege in privileges]
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
