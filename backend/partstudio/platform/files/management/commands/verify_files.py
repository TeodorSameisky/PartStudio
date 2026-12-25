from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from partstudio.platform.files.store import verify


class Command(BaseCommand):
    help = "Find missing, damaged and unused files. Changes nothing."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--fast", action="store_true", help="Only check that files exist, not their content."
        )

    def handle(self, *args: Any, fast: bool, **options: Any) -> None:
        report = verify(read_content=not fast)
        for name in ("missing", "damaged", "unused"):
            for item in getattr(report, name):
                self.stdout.write(f"{name}: {item}")
        if not report.healthy:
            raise CommandError(str(report))
        self.stdout.write(self.style.SUCCESS(str(report)))
