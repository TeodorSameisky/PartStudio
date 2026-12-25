import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        migrations.swappable_dependency(settings.OAUTH2_PROVIDER_APPLICATION_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AllowedPrivilege",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "privilege",
                    models.CharField(
                        choices=[
                            ("part.view", "View parts"),
                            ("part.draft", "Create and edit part drafts"),
                            ("part.submit", "Submit parts for approval"),
                            ("part.approve", "Approve parts"),
                            (
                                "source.draft",
                                "Maintain MPNs and propose them for parts",
                            ),
                            ("source.approve", "Approve MPNs and their use in parts"),
                            (
                                "product.view",
                                "View products, PCBs and where parts are used",
                            ),
                            ("product.download", "Download manufacturing files"),
                            ("product.edit", "Edit products and PCB drafts"),
                            ("product.release", "Release PCB revisions"),
                            ("cost.view", "View offers, price lists and BOM costs"),
                            ("cost.edit", "Enter offers and import price lists"),
                            (
                                "import.run",
                                "Enter existing part numbers",
                            ),
                            ("kpn.manage", "Manage organisations and part numbers"),
                            ("category.manage", "Manage categories and parameters"),
                            (
                                "price.manage",
                                "Configure price providers and exchange rates",
                            ),
                            (
                                "user.manage",
                                "Manage users and roles (can grant any privilege)",
                            ),
                            ("audit.view", "View the audit log"),
                        ],
                        max_length=50,
                        unique=True,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="Connection",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("last_used_at", models.DateTimeField(null=True)),
                (
                    "application",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="connections",
                        to=settings.OAUTH2_PROVIDER_APPLICATION_MODEL,
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="connections",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["name"],
            },
        ),
        migrations.CreateModel(
            name="ConnectionPrivilege",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "privilege",
                    models.CharField(
                        choices=[
                            ("part.view", "View parts"),
                            ("part.draft", "Create and edit part drafts"),
                            ("part.submit", "Submit parts for approval"),
                            ("part.approve", "Approve parts"),
                            (
                                "source.draft",
                                "Maintain MPNs and propose them for parts",
                            ),
                            ("source.approve", "Approve MPNs and their use in parts"),
                            (
                                "product.view",
                                "View products, PCBs and where parts are used",
                            ),
                            ("product.download", "Download manufacturing files"),
                            ("product.edit", "Edit products and PCB drafts"),
                            ("product.release", "Release PCB revisions"),
                            ("cost.view", "View offers, price lists and BOM costs"),
                            ("cost.edit", "Enter offers and import price lists"),
                            (
                                "import.run",
                                "Enter existing part numbers",
                            ),
                            ("kpn.manage", "Manage organisations and part numbers"),
                            ("category.manage", "Manage categories and parameters"),
                            (
                                "price.manage",
                                "Configure price providers and exchange rates",
                            ),
                            (
                                "user.manage",
                                "Manage users and roles (can grant any privilege)",
                            ),
                            ("audit.view", "View the audit log"),
                        ],
                        max_length=50,
                    ),
                ),
                (
                    "connection",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="granted",
                        to="connections.connection",
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="connection",
            constraint=models.UniqueConstraint(
                fields=("user", "application"), name="connection_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="connectionprivilege",
            constraint=models.UniqueConstraint(
                fields=("connection", "privilege"), name="connection_privilege_once"
            ),
        ),
    ]
