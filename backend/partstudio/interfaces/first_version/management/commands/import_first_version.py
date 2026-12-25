from typing import Any

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from partstudio.interfaces.first_version.convert import Import
from partstudio.interfaces.first_version.old import NotReadable, OldDatabase
from partstudio.interfaces.first_version.write import unprotected
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.files.models import StoredFile
from partstudio.platform.identity.models import User


class Command(BaseCommand):
    help = (
        "Copy everything from a database of the first version of PartStudio into this new, empty "
        "one. The old database is only read. Files stay where they are in the storage."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("url", help="The old database, as postgres://user:password@host/name")

    def handle(self, *args: Any, url: str, **options: Any) -> None:
        for model in (User, StoredFile, AuditEvent):
            if model._default_manager.exists():
                raise CommandError(
                    "This database is already in use. Import into a new, empty database."
                )
        try:
            with OldDatabase(url) as old:
                old.check()
                run = Import(old)
                with transaction.atomic(), unprotected():
                    run.run()
        except NotReadable as error:
            raise CommandError(str(error)) from error
        for name, number in run.counts.items():
            self.stdout.write(f"{number:>7} {name}")
        self.stdout.write(self.style.SUCCESS("Everything was copied."))
        self.stdout.write("AI clients have to be connected again.")
        if run.not_administrators:
            roles = ", ".join(run.not_administrators)
            self.stdout.write(f"Only administrators manage categories now, not: {roles}.")
        self.stdout.write("Comparing the files with the storage:")
        call_command("verify_files", fast=True, stdout=self.stdout, stderr=self.stderr)
