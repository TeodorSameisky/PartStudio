"""PartStudio as the sign-in server for AI clients."""

import re
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, RefreshToken

from partstudio.interfaces.web import oauth
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.connections.models import AllowedPrivilege, Connection
from partstudio.platform.connections.rules import tidy
from partstudio.platform.connections.tokens import caller_of
from partstudio.platform.identity.models import User
from tests.oauth_client import (
    HERE,
    MCP,
    READ,
    authorize,
    connect,
    exchange,
    register,
    renew,
    request_for,
)

AUTHORIZE = "/oauth/authorize/"


@pytest.fixture(autouse=True)
def no_limits_left_over(db):
    cache.clear()


def others():
    """Without KiCad, which every installation knows."""
    return Application.objects.exclude(client_id="kicad")


def person(tokens):
    caller = caller_of(f"Bearer {tokens['access_token']}")
    return caller and caller.user


def test_a_client_finds_the_way_to_sign_in(client):
    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == MCP and resource["authorization_servers"] == [HERE]
    assert client.get("/.well-known/oauth-protected-resource/other").status_code == 404
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == HERE
    assert server["authorization_endpoint"] == f"{HERE}{AUTHORIZE}"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["response_types_supported"] == ["code"]
    assert server["client_id_metadata_document_supported"] is True
    assert "introspection_endpoint" not in server


def test_the_whole_sign_in(client, ada):
    tokens = connect(client, ada)
    assert person(tokens) == ada and person(tokens).privileges == set(READ)
    connection = Connection.objects.get()
    assert (connection.user, connection.name) == (ada, "Test client")
    assert connection.last_used_at
    assert AuditEvent.objects.filter(action="connection.created").count() == 1
    # Neither token can be read from the database.
    assert not AccessToken.objects.filter(token=tokens["access_token"]).exists()
    assert not RefreshToken.objects.filter(token=tokens["refresh_token"]).exists()


def test_a_token_can_be_renewed_once(client, ada):
    tokens = connect(client, ada)
    renewed = renew(client, tokens).json()
    assert person(renewed) == ada
    assert renew(client, tokens).status_code == 400
    # Someone used a copy: everything from it stops working.
    assert person(renewed) is None


def test_a_connection_pauses_without_a_recent_sign_in(client, ada, settings):
    tokens = connect(client, ada)

    def signed_in(days):
        User.objects.filter(pk=ada.pk).update(last_login=timezone.now() - timedelta(days=days))

    signed_in(8)
    assert person(tokens) is None
    refused = renew(client, tokens)
    assert (refused.status_code, refused.json()["error"]) == (400, "invalid_grant")
    settings.MCP_SIGN_IN_DAYS = 30
    assert person(tokens) == ada
    settings.MCP_SIGN_IN_DAYS = 7
    signed_in(0)  # the same connection goes on
    assert person(tokens) == ada
    renewed = {**renew(client, tokens).json(), "client_id": tokens["client_id"]}
    assert person(renewed) == ada
    User.objects.filter(pk=ada.pk).update(is_active=False)
    assert person(renewed) is None and renew(client, renewed).status_code == 400


def test_the_page_shows_who_asks_and_always_asks(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    for _ in range(2):  # also after it was allowed once
        response = client.get(AUTHORIZE, request_for(client_id, approval_prompt="auto"))
        page = response.content.decode()
        assert "Connect Test client?" in page
        assert "Not verified" in page and "An app on this computer" in page
        assert "View offers" not in page and "cost.view" not in page
        authorize(client, client_id)


def checked(response):
    return re.findall(r'value="([a-z.]+)" checked', response.content.decode())


def test_people_choose_what_a_client_may_prepare(client, ada):
    AllowedPrivilege.objects.create(privilege="part.draft")
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    page = client.get(AUTHORIZE, request_for(client_id))
    assert "It may prepare" in page.content.decode()
    assert checked(page) == ["part.view", "product.view"]  # drafts only if somebody wants them
    wrong = authorize(client, client_id, ["product.view", "part.draft"])
    assert "also has to read" in wrong.content.decode()
    assert checked(wrong) == ["product.view", "part.draft"]  # nobody has to choose again
    wanted = ["part.view", "part.draft"]
    tokens = exchange(client, client_id, authorize(client, client_id, wanted)).json()
    assert person(tokens).privileges == set(wanted)
    assert checked(client.get(AUTHORIZE, request_for(client_id))) == wanted


def test_signing_in_needs_an_account(client):
    client_id = register(client).json()["client_id"]
    response = client.get(AUTHORIZE, request_for(client_id))
    assert response.status_code == 302 and "login" in response["Location"]


def test_the_proof_key_is_required(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, code_challenge="", code_challenge_method="")
    assert "code=" not in response.get("Location", "")
    assert not Connection.objects.exists()
    response = authorize(client, client_id)
    assert exchange(client, client_id, response, code_verifier="w" * 64).status_code == 400


def test_a_token_for_something_else_is_refused(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, resource="https://other.example/mcp")
    assert response.status_code == 200 and MCP in response.content.decode()
    # Without a wish, the token is still only for this endpoint.
    tokens = exchange(client, client_id, authorize(client, client_id, resource="")).json()
    assert AccessToken.objects.get().resource == [MCP]
    AccessToken.objects.update(resource=["https://other.example/mcp"])
    assert person(tokens) is None


def test_cancelling_connects_nothing(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = client.post(AUTHORIZE, {**request_for(client_id), "privileges": READ})
    assert "error=access_denied" in response["Location"]
    assert not Connection.objects.exists()


@pytest.mark.parametrize("privileges", [[], ["cost.view"], ["user.manage"], ["nonsense"]])
def test_only_offered_privileges_can_be_given(client, ada, privileges):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, privileges)
    assert response.status_code == 200 and 'class="errorlist' in response.content.decode()
    assert not Connection.objects.exists()


@pytest.mark.parametrize(
    "uri",
    [
        "http://evil.example/callback",
        "javascript:alert(1)",
        "myapp://callback",
        "http://localhost.evil.example/",
        "",
    ],
)
def test_codes_only_go_to_safe_addresses(client, uri):
    assert not oauth._safe_address(uri)
    assert register(client, redirect_uris=[uri]).status_code == 400


@pytest.mark.parametrize(
    "changes",
    [
        {"redirect_uris": []},
        {"redirect_uris": "https://a.example"},
        {"grant_types": ["client_credentials"]},
        {"client_name": 5},
    ],
)
def test_odd_registrations_are_refused(client, changes):
    assert register(client, **changes).status_code == 400
    assert not others().exists()


@pytest.mark.parametrize("body", ["", "null", "[" * 5_000, "[" * 100_000], ids=len)
def test_a_registration_that_cannot_be_read_is_refused(client, body):
    assert client.post("/oauth/register/", body, "application/json").status_code == 400


def test_registration_is_limited_and_gives_nothing(client, monkeypatch):
    monkeypatch.setattr(oauth, "REGISTRATIONS_PER_HOUR", 2)
    answer = register(client).json()
    assert "registration_access_token" not in answer and not AccessToken.objects.exists()
    assert register(client).status_code == 201
    assert register(client).status_code == 401
    assert client.get(f"/oauth/register/{answer['client_id']}/").status_code == 404


def test_unused_clients_are_deleted(client, ada):
    kept = connect(client, ada)["client_id"]
    register(client)
    Application.objects.update(updated=timezone.now() - timedelta(days=40))
    tidy()
    assert [app.client_id for app in others()] == [kept]
    assert Application.objects.filter(client_id="kicad").exists()  # it never registers


def test_the_other_pages_of_the_library_do_not_exist():
    for name in ("list", "authorized-token-list", "introspect"):
        with pytest.raises(Exception, match="not found"):
            reverse(f"oauth2_provider:{name}")
