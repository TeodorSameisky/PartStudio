"""PartStudio with the example library, for the end-to-end tests in frontend/e2e.

    uv run python -m tests.e2e

It shows the built app (npm run build) and needs the PostgreSQL of the other tests. Every start
makes its own database anew, so the tests always find the same data. A worker runs beside it, and a
small sign-in provider that signs in Erin, who is not in the library.
"""

import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import django
import psycopg
from django.apps import apps
from django.core.management import call_command
from django.core.servers.basehttp import WSGIServer
from django.utils import timezone
from psycopg import sql

from tests.fake_oidc import CLIENT_ID, CLIENT_SECRET, FakeProvider

BACKEND = Path(__file__).resolve().parents[1]
SERVER = os.environ.get("DATABASE_URL", "postgres://postgres:test@127.0.0.1:55432/postgres")
DATABASE = "partstudio_e2e"
ADDRESS = "127.0.0.1:8765"
BASE_URL = "http://localhost:8765"  # browsers accept security keys here, but not on an IP address
PASSWORD = "only-for-the-end-to-end-tests"  # frontend/e2e/test.ts knows it too


def main() -> None:
    with (
        alone(),
        FakeProvider() as provider,
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder,
    ):
        provider.person |= {"preferred_username": "erin", "name": "Erin Example"}
        new_database()
        os.environ.update(
            DJANGO_SETTINGS_MODULE="partstudio.config.settings",
            DATABASE_URL=f"{SERVER.rpartition('/')[0]}/{DATABASE}",
            BASE_URL=BASE_URL,
            DEBUG="true",
            SECRET_KEY="only-for-tests-only-for-tests-only-for-tests",
            STORAGE_BACKEND="folder",
            STORAGE_FOLDER=folder,
            TIME_ZONE="Europe/Berlin",
            LOG_FORMAT="text",
            LOG_LEVEL="ERROR",
            SOURCE_COMMIT="0123456789abcdef0123456789abcdef01234567",
            MCP_ENABLED="true",
            EXCHANGE_RATES_URL="off",
            OIDC_ISSUER_URL=provider.issuer,
            OIDC_CLIENT_ID=CLIENT_ID,
            OIDC_CLIENT_SECRET=CLIENT_SECRET,
        )
        django.setup()
        call_command("migrate", verbosity=0)
        call_command("createcachetable")
        call_command("load_example", password=PASSWORD)
        ask_digikey()
        # An account of its own for the security key, because a key changes how everybody signs in.
        os.environ["DJANGO_SUPERUSER_PASSWORD"] = PASSWORD
        call_command("createsuperuser", username="backup", email="", interactive=False)
        # Several browsers that start together open more connections than Django lets wait.
        WSGIServer.request_queue_size = 100
        with worker():
            call_command("runserver", ADDRESS, "--noreload")


@contextmanager
def alone() -> Iterator[None]:
    """A second server would delete the database of the first one."""
    with psycopg.connect(SERVER, autocommit=True) as connection:
        lock = connection.execute("SELECT pg_try_advisory_lock(hashtext(%s))", [DATABASE])
        if lock.fetchone() != (True,):
            sys.exit("A server with the example library is already running or starting.")
        yield


def new_database() -> None:
    name = sql.Identifier(DATABASE)
    with psycopg.connect(SERVER, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(name))


def ask_digikey() -> None:
    """What it counted until now. Nobody has a key here, so nobody can really ask it."""
    provider = apps.get_model("pricing", "Provider").objects.get(code="digikey")
    usage = apps.get_model("pricing", "ProviderUsage").objects
    days = [132, 1000, 640, 0, 0, 415, 380, 512, 290, 75]  # today first
    for ago, used in enumerate(days * 3):
        usage.create(provider=provider, day=timezone.localdate() - timedelta(ago), used=used)


@contextmanager
def worker() -> Iterator[None]:
    command = [sys.executable, "manage.py", "procrastinate", "worker"]
    with subprocess.Popen(command, cwd=BACKEND) as process:  # noqa: S603  # our own worker
        try:
            yield
        finally:
            process.terminate()


if __name__ == "__main__":
    main()
