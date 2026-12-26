import pytest
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.core.management.base import SystemCheckError
from django.db import connection
from django.urls import get_resolver

from partstudio.interfaces.eda.kicad import urls as kicad
from partstudio.interfaces.web import views


@pytest.fixture
def built(settings, tmp_path):
    """A stand-in for the built app."""
    settings.FRONTEND_DIR = tmp_path
    views._built.cache_clear()
    yield tmp_path / "index.html"
    views._built.cache_clear()


# --- Health ----------------------------------------------------------------


def test_health_needs_no_sign_in_and_no_host_name(client, db):
    for path in ("/healthz", "/readyz"):
        assert client.get(path, headers={"host": "127.0.0.1"}).json() == {"status": "ok"}


def test_not_ready_while_migrations_are_pending(client, db, monkeypatch):
    plan = "django.db.migrations.executor.MigrationExecutor.migration_plan"
    monkeypatch.setattr(plan, lambda *args: ["pending"])
    # Every process checks the migrations until they are complete once.
    client.handler.load_middleware()
    answer = client.get("/readyz")
    assert (answer.status_code, answer.json()["problem"]) == (
        503,
        "database migrations are pending",
    )


def test_the_database_of_the_first_version_is_refused(db):
    call_command("check", databases=["default"])
    with connection.cursor() as cursor:
        cursor.execute("CREATE TABLE accounts_userrole (id int)")
    with pytest.raises(SystemCheckError, match=r"first version(.|\n)*import_first_version"):
        call_command("check", databases=["default"])


# --- Headers and logs ------------------------------------------------------


def test_pages_only_load_what_partstudio_serves(client, db):
    policy = client.get("/accounts/login/")["Content-Security-Policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy


def test_every_request_has_an_id_and_one_line(client, db, caplog):
    caplog.set_level("INFO", "partstudio.requests")
    answer = client.get("/accounts/login/?q=secret-project", headers={"X-Request-ID": "abc-12345"})
    assert answer["X-Request-ID"] == "abc-12345"
    [line] = [record for record in caplog.records if record.name == "partstudio.requests"]
    assert (line.path, line.status) == ("/accounts/login/", 200)
    assert "secret-project" not in line.getMessage() + str(vars(line))
    odd = client.get("/accounts/login/", headers={"X-Request-ID": "x\nforged"})
    assert len(odd["X-Request-ID"]) == 32


# --- The app ---------------------------------------------------------------


def test_the_app_needs_a_sign_in(client, db, built):
    built.write_text("<title>App</title>")
    answer = client.get("/parts/1102-001?tab=history")
    assert answer.status_code == 302
    assert answer["Location"] == "/accounts/login/?next=/parts/1102-001%3Ftab%3Dhistory"


def test_every_address_loads_the_app(client, ada, built):
    client.force_login(ada)
    assert client.get("/").status_code == 503  # not built yet
    built.write_text("<title>App</title>")
    for path in ("/", "/parts", "/pcbs/some-id/revisions/A"):
        answer = client.get(path)
        assert answer.content == b"<title>App</title>"
        assert answer["Cache-Control"] == "no-cache" and "csrftoken" in answer.cookies


@pytest.mark.parametrize("path", ["/static/none.js", "/accounts/signup/", "/oauth/x", "/api/x"])
def test_other_areas_do_not_load_the_app(client, ada, built, path):
    built.write_text("<title>App</title>")
    client.force_login(ada)
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("file", ["pages.css", "favicon.svg", "security-key.js"])
def test_the_files_of_the_sign_in_pages_exist(file):
    assert finders.find(f"web/{file}")


def test_no_address_is_open_by_accident(client, db):
    """Everything answers with the sign-in page, except what is listed here."""
    open_on_purpose = {
        "account_login",
        "account_logout",  # leads to the sign-in page
        "mfa_authenticate",  # leads there too, unless the password was just entered
        "account_inactive",
        "socialaccount_login_cancelled",
        "socialaccount_login_error",
        "openid_connect_login",
        "openid_connect_callback",
        "oauth-server-metadata",
        "token",
        "revoke-token",
        "dcr-register",
        "dcr-register-management",
        "mcp",  # checks the token itself
        "kicad-provider",
        "kicad-panel",  # shows that somebody has to sign in, KiCad does the rest
        "kicad-panel-parts",
        "kicad-panel-start",  # checks the token
        "kicad-panel-enter",
    }
    found = {}

    def walk(patterns):
        for pattern in patterns:
            if hasattr(pattern, "url_patterns"):
                walk(pattern.url_patterns)
            else:
                view = pattern.callback
                found[pattern.name or view.__name__] = getattr(view, "login_required", True)

    walk(get_resolver().url_patterns)
    # What KiCad asks for needs a key, see tests/interfaces/eda/test_access.py.
    open_on_purpose |= {str(pattern.name) for pattern in kicad.urlpatterns}
    opened = {name for name, needs_sign_in in found.items() if not needs_sign_in}
    assert opened - open_on_purpose == {"protected_resource"}
