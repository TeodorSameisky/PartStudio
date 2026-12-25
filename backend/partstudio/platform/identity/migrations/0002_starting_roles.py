from django.db import migrations

VIEWER = ["part.view", "product.view"]
ENGINEER = [
    *VIEWER,
    *("part.draft", "part.submit", "source.draft"),
    *("product.download", "product.edit", "cost.view", "cost.edit"),
]
ROLES = {
    "Viewer": ("Looks up parts.", VIEWER),
    "Engineer": ("Prepares parts, MPNs and PCBs for approval.", ENGINEER),
    "Librarian": (
        "Prepares the library, also parts that already have a number.",
        [*ENGINEER, "import.run"],
    ),
    "Approver": (
        "Approves parts and MPNs and releases PCBs.",
        [
            *VIEWER,
            *("part.approve", "source.approve"),
            *("product.download", "product.release", "cost.view"),
        ],
    ),
    "Administrator": (
        "Manages people, roles, categories, organisations and prices.",
        [
            *VIEWER,
            *("user.manage", "audit.view", "kpn.manage", "category.manage", "price.manage"),
            "cost.view",
        ],
    ),
}


def create_roles(apps, schema_editor):
    """Roles to begin with. Administrators can change them and add their own."""
    Role = apps.get_model("identity", "Role")
    RolePrivilege = apps.get_model("identity", "RolePrivilege")
    for name, (description, privileges) in ROLES.items():
        role = Role.objects.create(name=name, description=description)
        RolePrivilege.objects.bulk_create(
            [RolePrivilege(role=role, privilege=code) for code in privileges]
        )


class Migration(migrations.Migration):
    dependencies = [("identity", "0001_initial")]
    operations = [migrations.RunPython(create_roles, migrations.RunPython.noop)]
