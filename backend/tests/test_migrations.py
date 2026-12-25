"""The migrations fit the models."""

from django.core.management import call_command


def test_no_migration_is_missing(db) -> None:
    """Otherwise run "manage.py makemigrations"."""
    call_command("makemigrations", check=True, dry_run=True, verbosity=1)
