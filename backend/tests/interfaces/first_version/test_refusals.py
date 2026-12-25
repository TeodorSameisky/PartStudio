"""The import refuses whatever could go wrong before it writes anything."""

import psycopg
import pytest
from django.core.management import CommandError, call_command
from django.db import connection

from partstudio.platform.identity.models import User
from tests.interfaces.first_version.conftest import address_of


def test_only_into_an_empty_database(ada: User, old_database: str) -> None:
    with pytest.raises(CommandError, match="already in use"):
        call_command("import_first_version", old_database)


def test_only_from_an_up_to_date_first_version(db: None, old_database: str) -> None:
    with pytest.raises(CommandError, match="not a database of the first version"):
        call_command("import_first_version", address_of(connection.settings_dict["NAME"]))
    with pytest.raises(CommandError, match="cannot be reached"):
        call_command("import_first_version", address_of("does_not_exist"))
    with psycopg.connect(old_database, autocommit=True) as old:
        last = ("products", "0013_protect_discarded")
        old.execute("DELETE FROM django_migrations WHERE (app, name) = (%s, %s)", last)
        try:
            with pytest.raises(CommandError, match=r"not up to date.*0013_protect_discarded"):
                call_command("import_first_version", old_database)
        finally:
            old.execute("INSERT INTO django_migrations VALUES (999, %s, %s, now())", last)
    assert not User.objects.exists()
