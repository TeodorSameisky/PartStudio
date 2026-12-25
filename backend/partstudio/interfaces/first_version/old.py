"""Reads the old database, in one consistent state and without a chance to change it."""

from collections.abc import Iterator
from types import TracebackType
from typing import Any, Self

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

type Row = dict[str, Any]

# The last migrations of the first version. Its database must have them all.
LAST_MIGRATIONS = {
    "accounts": "0012_product_privilege",
    "audit": "0004_searchable",
    "connections": "0004_product_privilege",
    "costs": "0002_published_rates",
    "files": "0001_initial",
    "parts": "0006_do_not_use",
    "prices": "0005_help_text",
    "products": "0013_protect_discarded",
    "reviews": "0003_mpn_approval",
    "sources": "0008_discarded",
}


class NotReadable(Exception):
    """The message is written for the person who started the import."""


class OldDatabase:
    def __init__(self, url: str) -> None:
        try:
            self._connection = psycopg.connect(url, row_factory=dict_row)
        except psycopg.Error as error:
            raise NotReadable(f"The old database cannot be reached: {error}") from error
        self._connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        self._connection.read_only = True

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._connection.close()

    def check(self) -> None:
        """Refuse a database that is something else, or not up to date."""
        found = self._connection.execute("SELECT to_regclass('accounts_userrole') AS name")
        row = found.fetchone()
        if not row or not row["name"]:
            raise NotReadable("This is not a database of the first version of PartStudio.")
        rows = self._connection.execute("SELECT app, name FROM django_migrations")
        done = {(row["app"], row["name"]) for row in rows}
        missing = [
            f"{app} {name}" for app, name in LAST_MIGRATIONS.items() if (app, name) not in done
        ]
        if missing:
            raise NotReadable(
                "The old database is not up to date. Start the last release of the first "
                f"version once, which updates it. Missing: {', '.join(missing)}."
            )

    def rows(self, table: str, *, order: str = "id") -> Iterator[Row]:
        """All rows of a table, without loading them all at once."""
        query = sql.SQL("SELECT * FROM {} ORDER BY {}").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, order.split()))
        )
        with self._connection.cursor(name=f"read_{table}") as cursor:
            cursor.itersize = 1000
            yield from cursor.execute(query)
