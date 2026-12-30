"""KiCad's panel “Remote Symbols”: the sign-in, and what the page can do with it."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from partstudio.interfaces.web import views
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.connections.models import Connection
from partstudio.platform.connections.rules import disconnect
from partstudio.platform.connections.tokens import caller_of
from partstudio.platform.identity.models import RoleAssignment, User
from partstudio.platform.reviews.steps import submit
from tests import oauth_client as oauth
from tests import world
from tests.interfaces.api.client import address, operations

START, PAGE = "/kicad/panel/start", "/kicad/panel"
PARTS = "/kicad/panel/parts"  # the same page, after the sign-in
LIST = "/api/v1/kicad/components"

# What the page in KiCad needs. Everything else asks for a session.
OPEN_TO_THE_PANEL = {
    "list_components",
    "get_component",
    "get_component_files",
    "list_trials",
    "get_trial",
    "get_trial_files",
    "list_categories",
    "get_cad_drawing",
    "get_cad_spots",
}


@pytest.fixture(autouse=True)
def no_codes_left_over(db):
    cache.clear()


def start(tokens, **more):
    data = {"access_token": tokens["access_token"], "next_url": "https://elsewhere.example", **more}
    return Client().post(START, data, "application/json")


def web_view(tokens):
    """The browser inside of KiCad, after it opened the address that works once."""
    browser = Client()
    address = start(tokens).json()["nonce_url"].removeprefix(oauth.HERE)
    answer = browser.get(address)
    assert (answer.status_code, answer["Location"]) == (302, PARTS)
    return browser


@pytest.fixture
def panel(client, ada):
    return web_view(oauth.connect_kicad(client, ada))


# --- What KiCad reads first ------------------------------------------------


def test_kicad_finds_everything_from_the_address_of_partstudio(client, settings):
    found = client.get("/.well-known/kicad-remote-provider").json()
    assert found["panel_url"] == f"{oauth.HERE}{PAGE}"
    assert found["session_bootstrap_url"] == f"{oauth.HERE}{START}"
    assert found["allow_insecure_localhost"] is True
    sign_in = found["auth"]
    server = client.get(sign_in["metadata_url"].removeprefix(oauth.HERE)).json()
    assert {"authorization_endpoint", "token_endpoint", "revocation_endpoint"} <= server.keys()
    assert (sign_in["client_id"], sign_in["scopes"]) == ("kicad", ["library"])
    settings.HTTPS = True
    assert "allow_insecure_localhost" not in client.get("/.well-known/kicad-remote-provider").json()


@pytest.mark.parametrize("address", [PAGE, PARTS])
def test_the_page_needs_no_sign_in(client, settings, tmp_path, address):
    """It says itself what is missing. KiCad has to load it first."""
    settings.FRONTEND_DIR = tmp_path
    (tmp_path / "panel.html").write_text("<title>Panel</title>")
    views._built.cache_clear()
    assert client.get(address).content == b"<title>Panel</title>"
    views._built.cache_clear()


# --- Signing in ------------------------------------------------------------


def test_the_whole_sign_in(client, ada, panel):
    assert panel.get(LIST).status_code == 200
    connection = Connection.objects.get()
    assert (connection.user, connection.name) == (ada, "KiCad")
    assert connection.last_used_at
    assert set(connection.granted.values_list("privilege", flat=True)) == {
        "part.view",
        "cad.download",
    }
    assert AuditEvent.objects.latest("at").action == "kicad_panel.created"


def test_the_person_agrees_every_time(client, ada):
    client.force_login(ada)
    for _ in range(2):
        asked = oauth.request_for("kicad", **oauth.KICAD, approval_prompt="auto")
        page = client.get("/oauth/authorize/", asked)
        assert "Connect KiCad?" in page.content.decode()
        oauth.authorize(client, "kicad", (), **oauth.KICAD)


def test_people_who_may_not_download_are_told(client, viewer):
    client.force_login(viewer)
    asked = oauth.request_for("kicad", **oauth.KICAD)
    page = client.get("/oauth/authorize/", asked).content.decode()
    assert "Use the library in an EDA tool" in page and "Connect KiCad?" not in page
    assert "Location" not in oauth.authorize(client, "kicad", (), **oauth.KICAD)
    assert not Connection.objects.exists()


def test_the_code_only_goes_back_to_this_computer(client, ada):
    client.force_login(ada)
    wanted = {**oauth.KICAD, "redirect_uri": "https://elsewhere.example/oauth/callback"}
    answer = oauth.authorize(client, "kicad", (), **wanted)
    assert "Location" not in answer and not Connection.objects.exists()


def test_an_address_works_once_and_not_for_long(client, ada, monkeypatch):
    tokens = oauth.connect_kicad(client, ada)
    address = start(tokens).json()["nonce_url"].removeprefix(oauth.HERE)
    first, second = Client(), Client()
    assert first.get(address)["Location"] == PARTS and second.get(address)["Location"] == PAGE
    assert (first.get(LIST).status_code, second.get(LIST).status_code) == (200, 401)
    monkeypatch.setattr("partstudio.platform.connections.panel.CODE_LASTS", 0)
    late = start(tokens).json()["nonce_url"].removeprefix(oauth.HERE)
    assert not Client().get(late).cookies


@pytest.mark.parametrize(
    "body",
    ["", "[]", "{}", "null", '{"access_token": 5}', "[" * 100_000],
    ids=lambda body: body[:20] or "nothing",
)
def test_nothing_starts_without_a_token(client, body):
    assert client.post(START, body, "application/json").status_code in (400, 401)


# --- What a sign-in is good for --------------------------------------------


def test_a_token_is_for_kicad_or_for_ai_clients(client, ada):
    kicad, other = oauth.connect_kicad(client, ada), oauth.connect(client, ada)
    assert caller_of(f"Bearer {kicad['access_token']}") is None
    assert caller_of(f"Bearer {other['access_token']}").user == ada
    assert (start(kicad).status_code, start(other).status_code) == (200, 401)
    for client_id, scope in (("kicad", "partstudio"), (other["client_id"], "library")):
        client.force_login(ada)
        back = oauth.KICAD["redirect_uri"] if client_id == "kicad" else oauth.BACK
        asked = oauth.request_for(client_id, scope=scope, redirect_uri=back)
        answer = client.get("/oauth/authorize/", asked)
        assert "error=invalid_scope" in answer["Location"]


def test_the_page_can_only_read_the_library(panel):
    known = {
        details["operationId"]
        for method, path, details in operations()
        if panel.generic(method, address(path), "{}", "application/json").status_code != 401
    }
    assert known == OPEN_TO_THE_PANEL
    assert panel.get("/parts").status_code == 302  # to the sign-in
    assert panel.get("/api/v1/categories").status_code == 200


def test_what_waits_for_somebody_who_may_approve(client, ada, ben, resistors):
    """The connection cannot approve anything, but it shows what waits for this person."""
    part = world.new_part(ada, resistors, "Resistor")
    world.new_cad(ada, part)
    submit(ada, part.shown, part.shown.version)
    panel = web_view(oauth.connect_kicad(client, ben))
    assert [row["kpn"] for row in panel.get("/api/v1/kicad/reviews").json()["waiting"]] == [
        "1102-001"
    ]
    steps = f"/api/v1/reviews/part_revision/{part.shown.pk}/steps"
    assert panel.post(steps, {"step": "approve"}, "application/json").status_code == 401


def test_whoever_may_more_still_only_reads_there(client, make_user, resistors):
    """The person stays limited to the library, whatever their roles are."""
    chief = make_user("chief", "part.view", "cad.download", "category.manage")
    panel = web_view(oauth.connect_kicad(client, chief))
    assert panel.get("/api/v1/categories").status_code == 200
    assert panel.get("/api/v1/categories/1102").status_code == 401
    change = {"name": "Changed"}
    assert panel.put("/api/v1/categories/1102", change, "application/json").status_code == 401


def test_the_cookie_is_kept_from_everything_else(client, ada, settings):
    settings.HTTPS = True
    address = start(oauth.connect_kicad(client, ada)).json()["nonce_url"]
    cookie = Client().get(address.removeprefix(oauth.HERE)).cookies["kicad_panel"]
    assert cookie["httponly"] and cookie["secure"]
    assert (cookie["samesite"], cookie["path"]) == ("Strict", "/api/")


def test_a_changed_cookie_means_nobody(panel):
    panel.cookies["kicad_panel"] = "x" + panel.cookies["kicad_panel"].value
    assert panel.get(LIST).status_code == 401


# --- When it ends ----------------------------------------------------------


def test_it_goes_on_while_kicad_renews_its_token(client, ada):
    tokens = oauth.connect_kicad(client, ada)
    panel = web_view(tokens)
    renewed = {**oauth.renew(client, tokens).json(), "client_id": "kicad"}
    assert panel.get(LIST).status_code == 200
    assert web_view(renewed).get(LIST).status_code == 200


def test_it_ends_when_kicad_opens_the_page_without_a_token(panel):
    """That is all that PartStudio notices of the button “Sign Out” in KiCad's settings."""
    panel.get(PARTS)  # somebody loads the page again
    assert panel.get(LIST).status_code == 200
    panel.get(PAGE)
    assert panel.get(LIST).status_code == 401


def test_it_ends_when_kicad_signs_out(client, ada):
    tokens = oauth.connect_kicad(client, ada)
    panel, other = web_view(tokens), web_view(oauth.connect_kicad(client, ada))
    sent = {"token": tokens["refresh_token"], "client_id": "kicad"}
    assert client.post("/oauth/revoke/", sent).status_code == 200
    assert panel.get(LIST).status_code == 401
    assert other.get(LIST).status_code == 200  # another computer of the same person


def test_it_ends_when_somebody_disconnects_it(ada, boss, panel):
    disconnect(boss, Connection.objects.get())
    assert panel.get(LIST).status_code == 401
    assert AuditEvent.objects.latest("at").action == "kicad_panel.removed"


def test_it_ends_with_the_rights_of_the_person(ada, panel):
    def of_ada(**changes):
        User.objects.filter(pk=ada.pk).update(**changes)

    now = timezone.now()
    of_ada(last_login=now - timedelta(days=31))
    assert panel.get(LIST).status_code == 401
    of_ada(last_login=now)
    assert panel.get(LIST).status_code == 200
    RoleAssignment.objects.filter(user=ada).delete()
    assert panel.get(LIST).status_code == 403
    of_ada(is_active=False)
    assert panel.get(LIST).status_code == 401
