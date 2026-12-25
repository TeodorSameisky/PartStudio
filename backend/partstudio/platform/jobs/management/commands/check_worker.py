from typing import Any

from django.core.management.base import BaseCommand, CommandError

from partstudio.platform.jobs.schedule import worker_is_running


class Command(BaseCommand):
    help = "Fails if no worker gave a sign of life in the last minute."

    def handle(self, *args: Any, **options: Any) -> None:
        if not worker_is_running():
            raise CommandError("The worker is not running.")
        self.stdout.write(self.style.SUCCESS("The worker is running."))
