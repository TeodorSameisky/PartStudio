from django.core.management.base import BaseCommand

from prices.services import delete_expired


class Command(BaseCommand):
    help = "Delete prices older than their provider's cache time. Run it every hour."

    def handle(self, **options):
        self.stdout.write(f"{delete_expired()} expired prices deleted.")
