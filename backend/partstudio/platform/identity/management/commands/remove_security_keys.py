from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from partstudio.platform.identity.models import User
from partstudio.platform.identity.security_keys import remove_all


class Command(BaseCommand):
    help = "Remove all security keys of an account, so that its password is enough again."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("username")

    def handle(self, *args: Any, username: str, **options: Any) -> None:
        user = User.objects.filter(username=username).first()
        if user is None:
            raise CommandError(f"There is no account with the username {username}.")
        removed = remove_all(user)
        if not removed:
            raise CommandError(f"{username} has no security keys.")
        keys = "1 security key" if removed == 1 else f"{removed} security keys"
        self.stdout.write(
            self.style.SUCCESS(f"Removed {keys}. {username} can sign in with the password alone.")
        )
