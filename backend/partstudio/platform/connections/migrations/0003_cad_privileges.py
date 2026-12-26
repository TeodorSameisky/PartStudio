from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("connections", "0002_starting_rules"),
    ]

    operations = [
        migrations.AlterField(
            model_name="allowedprivilege",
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
                unique=True,
            ),
        ),
        migrations.AlterField(
            model_name="connectionprivilege",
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
    ]
