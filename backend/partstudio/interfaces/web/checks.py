"""Checks that stop a deployment before it can do harm."""

from collections.abc import Sequence
from typing import Any

from django.core.checks import CheckMessage, Error, Tags, register
from django.db import connections

FIRST_VERSION = "accounts_userrole"  # a table that only the first version had


@register(Tags.database)
def database_is_ours(databases: Sequence[str] | None = None, **kwargs: Any) -> list[CheckMessage]:
    """The first version of PartStudio had another structure, which migrations cannot change."""
    found: list[CheckMessage] = []
    for alias in databases or []:
        connection = connections[alias]
        with connection.cursor() as cursor:
            tables = connection.introspection.table_names(cursor)
        if FIRST_VERSION in tables:
            found.append(
                Error(
                    "This is the database of the first version of PartStudio.",
                    hint="Create a new database and copy the data with “manage.py import_first_"
                    "version”. See docs/deployment.md.",
                    id="partstudio.E001",
                )
            )
    return found
