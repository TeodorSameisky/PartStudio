from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import Category
from partstudio.interfaces.example.content import Example
from partstudio.platform.identity.models import User


class Command(BaseCommand):
    help = (
        "Fill an empty database with an invented library: parts, MPNs, boards, products, prices "
        "and work that waits for approval. For development and for trying PartStudio out."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--password",
            help="Lets everybody in the example sign in with it: admin, ada, ben, chris and dana.",
        )

    def handle(self, *args: Any, password: str | None, **options: Any) -> None:
        if Category.objects.exists() or ManufacturerPart.objects.exists():
            raise CommandError("There is already something in this database.")
        with transaction.atomic():
            admin = User.objects.filter(is_superuser=True).first()
            if admin is None:
                admin = User.objects.create_superuser("admin", "admin@example.com", password)
            Example(admin, password).make()
        self.stdout.write(self.style.SUCCESS("The example is ready."))
