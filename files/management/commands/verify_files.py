from django.core.management.base import BaseCommand, CommandError

from files import services


class Command(BaseCommand):
    help = "Find missing, damaged and unused files. Changes nothing."

    def add_arguments(self, parser):
        parser.add_argument(
            "--fast", action="store_true", help="Only check that files exist, not their content."
        )

    def handle(self, *args, fast, **options):
        report = services.verify(read_content=not fast)
        for name in ("missing", "damaged", "unused"):
            for item in getattr(report, name):
                self.stdout.write(f"{name}: {item}")
        summary = (
            f"{report.checked} checked, {len(report.missing)} missing, "
            f"{len(report.damaged)} damaged, {len(report.unused)} unused"
        )
        if not report.healthy:
            raise CommandError(summary)
        self.stdout.write(self.style.SUCCESS(summary))
