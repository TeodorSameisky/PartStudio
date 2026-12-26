from django.db import migrations, models

# Who prepares parts also prepares their CAD data, and who approves parts approves it. Both, and
# only they, can use the library. Administrators can change this for every role.
GIVEN = {
    "part.draft": ("cad.edit", "cad.download"),
    "part.approve": ("cad.approve", "cad.download"),
}


def give_privileges(apps, schema_editor):
    RolePrivilege = apps.get_model("identity", "RolePrivilege")
    for known, new in GIVEN.items():
        for role in RolePrivilege.objects.filter(privilege=known).values_list("role", flat=True):
            for privilege in new:
                RolePrivilege.objects.get_or_create(role_id=role, privilege=privilege)


class Migration(migrations.Migration):

    dependencies = [
        ("identity", "0002_starting_roles"),
    ]

    operations = [
        migrations.AlterField(
            model_name="roleprivilege",
            name="privilege",
            field=models.CharField(
                choices=[
                    ("part.view", "View parts"),
                    ("part.draft", "Create and edit part drafts"),
                    ("part.submit", "Submit parts for approval"),
                    ("part.approve", "Approve parts"),
                    ("source.draft", "Maintain MPNs and propose them for parts"),
                    ("source.approve", "Approve MPNs and their use in parts"),
                    ("cad.edit", "Upload symbols, footprints and 3D models"),
                    ("cad.approve", "Approve symbols, footprints and 3D models"),
                    ("cad.download", "Use the library in an EDA tool"),
                    ("product.view", "View products, PCBs and where parts are used"),
                    ("product.download", "Download manufacturing files"),
                    ("product.edit", "Edit products and PCB drafts"),
                    ("product.release", "Release PCB revisions"),
                    ("cost.view", "View offers, price lists and BOM costs"),
                    ("cost.edit", "Enter offers and import price lists"),
                    ("import.run", "Enter existing part numbers"),
                    ("kpn.manage", "Manage organisations and part numbers"),
                    ("category.manage", "Manage categories and parameters"),
                    ("price.manage", "Configure price providers and exchange rates"),
                    ("user.manage", "Manage users and roles (can grant any privilege)"),
                    ("audit.view", "View the audit log"),
                ],
                max_length=50,
            ),
        ),
        migrations.RunPython(give_privileges, migrations.RunPython.noop),
    ]
