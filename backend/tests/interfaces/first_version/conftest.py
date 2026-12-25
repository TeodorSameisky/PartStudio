from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from django.db import connection

SQL = Path(__file__).with_name("first_version.sql").read_text(encoding="utf-8")


def address_of(name: str) -> str:
    server = connection.settings_dict
    login = f"{server['USER']}:{server['PASSWORD']}"
    return f"postgres://{login}@{server['HOST']}:{server['PORT']}/{name}"


@pytest.fixture(scope="session")
def old_database(django_db_setup: None) -> Iterator[str]:
    """A second database on the same server, as the first version left it."""
    name = f"{connection.settings_dict['NAME']}_first_version"
    with psycopg.connect(address_of("postgres"), autocommit=True) as server:
        server.execute(f"DROP DATABASE IF EXISTS {name}")
        server.execute(f"CREATE DATABASE {name}")
        with psycopg.connect(address_of(name)) as old:
            old.execute(SQL)
        yield address_of(name)
        server.execute(f"DROP DATABASE {name} WITH (FORCE)")
