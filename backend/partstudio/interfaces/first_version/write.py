"""Stores records as they are, although the database protects history from changes."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from itertools import batched

from django.db import connection
from django.db.models import AutoField, GeneratedField, Model


def insert(records: Iterable[Model]) -> int:
    """Records of one kind. `bulk_create` would set their dates of creation to now."""
    written = 0
    for rows in batched(records, 1000, strict=False):
        meta = rows[0]._meta
        fields = [
            field
            for field in meta.concrete_fields
            if not isinstance(field, AutoField | GeneratedField)
        ]
        names = ", ".join(connection.ops.quote_name(field.column) for field in fields)
        marks = ", ".join(["%s"] * len(fields))
        values = [
            [field.get_db_prep_save(getattr(row, field.attname), connection) for field in fields]
            for row in rows
        ]
        table = connection.ops.quote_name(meta.db_table)
        with connection.cursor() as cursor:
            # The names come from our own models.
            command = f"INSERT INTO {table} ({names}) VALUES ({marks})"  # noqa: S608
            cursor.executemany(command, values)
        written += len(rows)
    return written


@contextmanager
def unprotected() -> Iterator[None]:
    """Turn the triggers of the history tables off. Needs an open transaction.

    If anything fails, the transaction is undone and with it this change.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT relname FROM pg_trigger JOIN pg_class ON pg_class.oid = tgrelid "
            "WHERE NOT tgisinternal AND relnamespace = current_schema()::regnamespace "
            "AND relname NOT LIKE 'procrastinate%%' ORDER BY relname",
            [],
        )
        tables = [connection.ops.quote_name(name) for (name,) in cursor.fetchall()]
        for table in tables:
            cursor.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
    yield
    with connection.cursor() as cursor:
        # Checks all references now. A table with an open check cannot be altered.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for table in tables:
            cursor.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
