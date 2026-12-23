import base64
import hashlib
import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, RefreshToken

from accounts.models import User, UserRole
from audit.models import AuditEvent
from connections import oauth, services, tools
from connections.models import AllowedPrivilege, Connection
from costs import services as costs
from parts.models import Category, Part, PartRevision
from parts.services import create_part, edit_draft, start_revision
from prices.models import CachedPrice, Provider
from prices.providers import CONNECTIONS
from products import services as products
from products.models import Pcb, PcbRevision, Product
from products.parts_list import add_details, add_prices, used_parts
from reviews import services as reviews
from sources import services as sources
from sources.models import ManufacturerPart
from tests import helpers

HERE = "http://testserver"
MCP = f"{HERE}/mcp"
BACK = "http://127.0.0.1:7777/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode()[:-1]
READ = ["part.view", "product.view"]


@pytest.fixture(autouse=True)
def around(db, settings, tmp_path):
    cache.clear()
    settings.COST_CURRENCY = "EUR"
    settings.STORAGES = {
        **settings.STORAGES,
        "blobs": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": tmp_path, "allow_overwrite": True},
        },
    }


@pytest.fixture
def ada(make_user):
    return make_user(
        "ada",
        *("part.view", "part.draft", "source.draft", "product.view", "product.edit"),
        *("cost.view", "cost.edit", "export.run"),
    )


def register(client, **changes):
    data = {
        "client_name": "Test client",
        "redirect_uris": [BACK],
        "grant_types": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_method": "none",
        **changes,
    }
    return client.post(reverse("oauth2_provider:dcr-register"), data, "application/json")


def request_for(client_id, **changes):
    return {
        "client_id": client_id,
        "redirect_uri": BACK,
        "response_type": "code",
        "scope": "partstudio",
        "state": "s",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "resource": MCP,
        **changes,
    }


def authorize(client, client_id, privileges=READ, **changes):
    data = {**request_for(client_id, **changes), "privileges": privileges, "allow": "True"}
    return client.post(reverse("oauth2_provider:authorize"), data)


def exchange(client, client_id, response, **changes):
    assert "Location" in response, response.content.decode().split("<main")[-1]
    code = parse_qs(urlsplit(response["Location"]).query)["code"][0]
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "redirect_uri": BACK,
        "code_verifier": VERIFIER,
        **changes,
    }
    return client.post(reverse("oauth2_provider:token"), data)


@pytest.fixture
def connect(client):
    """Goes through the whole sign-in and returns the tokens."""

    def run(user, privileges=READ):
        client.force_login(user)
        client_id = register(client).json()["client_id"]
        tokens = exchange(client, client_id, authorize(client, client_id, privileges)).json()
        client.logout()
        return {**tokens, "client_id": client_id}

    return run


def ask(client, token, method, params=None, **headers):
    """An earlier client version, which needs no extra headers."""
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    headers = {"Authorization": f"Bearer {token}", **headers}
    return client.post("/mcp", message, "application/json", headers=headers)


def use(client, token, name, **arguments):
    answer = ask(client, token, "tools/call", {"name": name, "arguments": arguments}).json()
    return answer["result"]


# --- Signing in


def test_a_client_finds_the_way_to_sign_in(client):
    response = client.post("/mcp", {}, "application/json")
    assert response.status_code == 401
    where = f"{HERE}/.well-known/oauth-protected-resource/mcp"
    assert f'resource_metadata="{where}"' in response["WWW-Authenticate"]
    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == MCP and resource["authorization_servers"] == [HERE]
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == HERE
    assert server["authorization_endpoint"] == f"{HERE}/oauth/authorize/"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["response_types_supported"] == ["code"]
    assert server["client_id_metadata_document_supported"] is True
    assert "introspection_endpoint" not in server


def test_the_whole_sign_in(client, ada, connect):
    tokens = connect(ada)
    assert ask(client, tokens["access_token"], "ping").json()["result"] == {}
    connection = Connection.objects.get()
    assert (connection.user, connection.name) == (ada, "Test client")
    assert connection.last_used_at
    assert AuditEvent.objects.filter(action="connection.created").count() == 1
    # Neither token can be read from the database.
    assert not AccessToken.objects.filter(token=tokens["access_token"]).exists()
    assert not RefreshToken.objects.filter(token=tokens["refresh_token"]).exists()


def test_a_token_can_be_renewed_once(client, ada, connect):
    tokens = connect(ada)
    data = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "client_id": tokens["client_id"],
    }
    renewed = client.post(reverse("oauth2_provider:token"), data).json()
    assert ask(client, renewed["access_token"], "ping").status_code == 200
    assert client.post(reverse("oauth2_provider:token"), data).status_code == 400
    # Someone used a copy: everything from it stops working.
    assert ask(client, renewed["access_token"], "ping").status_code == 401


def test_a_connection_pauses_without_a_recent_sign_in(client, ada, connect, settings):
    tokens = connect(ada)
    data = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "client_id": tokens["client_id"],
    }

    def signed_in(days):
        User.objects.filter(pk=ada.pk).update(last_login=timezone.now() - timedelta(days=days))

    signed_in(8)
    assert ask(client, tokens["access_token"], "ping").status_code == 401
    refused = client.post(reverse("oauth2_provider:token"), data)
    assert (refused.status_code, refused.json()["error"]) == (400, "invalid_grant")
    settings.MCP_SIGN_IN_DAYS = 30
    assert ask(client, tokens["access_token"], "ping").status_code == 200
    settings.MCP_SIGN_IN_DAYS = 7
    signed_in(0)  # the same connection goes on
    assert ask(client, tokens["access_token"], "ping").status_code == 200
    renewed = client.post(reverse("oauth2_provider:token"), data).json()
    assert ask(client, renewed["access_token"], "ping").status_code == 200
    data["refresh_token"] = renewed["refresh_token"]
    User.objects.filter(pk=ada.pk).update(is_active=False)
    assert client.post(reverse("oauth2_provider:token"), data).status_code == 400


def test_sign_in_shows_who_asks_and_always_asks(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    url = reverse("oauth2_provider:authorize")
    for _ in range(2):  # also after it was allowed once
        response = client.get(url, request_for(client_id, approval_prompt="auto"))
        page = response.content.decode()
        assert "Connect Test client?" in page
        assert "Not verified" in page and "An app on this computer" in page
        assert "View prices" not in page and "cost.view" not in page
        authorize(client, client_id)


def test_signing_in_needs_an_account(client, db):
    client_id = register(client).json()["client_id"]
    response = client.get(reverse("oauth2_provider:authorize"), request_for(client_id))
    assert response.status_code == 302 and "login" in response["Location"]


def test_the_proof_key_is_required(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, code_challenge="", code_challenge_method="")
    assert "code=" not in response.get("Location", "")
    assert not Connection.objects.exists()
    response = authorize(client, client_id)
    assert exchange(client, client_id, response, code_verifier="w" * 64).status_code == 400


def test_a_token_for_something_else_is_refused(client, ada, connect):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, resource="https://other.example/mcp")
    assert response.status_code == 200 and MCP in response.content.decode()
    # Without a wish, the token is still only for this endpoint.
    tokens = exchange(client, client_id, authorize(client, client_id, resource="")).json()
    assert AccessToken.objects.get().resource == [MCP]
    AccessToken.objects.update(resource=["https://other.example/mcp"])
    assert ask(client, tokens["access_token"], "ping").status_code == 401


def test_cancelling_connects_nothing(client, ada):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    data = {**request_for(client_id), "privileges": READ}
    response = client.post(reverse("oauth2_provider:authorize"), data)
    assert "error=access_denied" in response["Location"]
    assert not Connection.objects.exists()


@pytest.mark.parametrize("privileges", [[], ["cost.view"], ["user.manage"], ["nonsense"]])
def test_only_offered_privileges_can_be_given(client, ada, privileges):
    client.force_login(ada)
    client_id = register(client).json()["client_id"]
    response = authorize(client, client_id, privileges)
    assert response.status_code in (200, 403)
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
def test_codes_only_go_to_safe_addresses(client, db, uri):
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
def test_odd_registrations_are_refused(client, db, changes):
    assert register(client, **changes).status_code == 400
    assert not Application.objects.exists()


def test_registration_is_limited_and_gives_nothing(client, db, monkeypatch):
    monkeypatch.setattr(oauth, "REGISTRATIONS_PER_HOUR", 2)
    answer = register(client).json()
    assert "registration_access_token" not in answer and not AccessToken.objects.exists()
    assert register(client).status_code == 201
    assert register(client).status_code == 401
    assert client.get(f"/oauth/register/{answer['client_id']}/").status_code == 404


def test_unused_clients_are_deleted(client, ada, connect):
    kept = connect(ada)["client_id"]
    register(client)
    Application.objects.update(updated=timezone.now() - timedelta(days=40))
    services.tidy()
    assert [app.client_id for app in Application.objects.all()] == [kept]


# --- What a connection may see


def test_every_limit_counts_on_every_call(client, ada, connect):
    token = connect(ada)["access_token"]

    def names():
        listed = ask(client, token, "tools/list").json()["result"]["tools"]
        return {tool["name"] for tool in listed}

    assert {"parts_in_products", "search_parts", "get_bom"} <= names()
    assert "bom_cost" not in names()  # not allowed by the administrator
    assert use(client, token, "bom_cost", pcb="x")["isError"]

    AllowedPrivilege.objects.filter(privilege="product.view").delete()
    assert "search_parts" in names() and "get_bom" not in names()

    UserRole.objects.filter(user=ada).delete()
    assert names() == set()
    ada.is_active = False
    ada.save()
    assert ask(client, token, "ping").status_code == 401


def test_a_user_can_limit_and_disconnect(client, ada, connect):
    token = connect(ada)["access_token"]
    connection = Connection.objects.get()
    client.force_login(ada)
    client.post(reverse("connection_edit", args=[connection.pk]), {"privileges": ["part.view"]})
    assert use(client, token, "get_bom", pcb="x")["isError"]
    assert "Test client" in client.get(reverse("connections")).content.decode()
    client.post(reverse("connection_disconnect", args=[connection.pk]))
    assert ask(client, token, "ping").status_code == 401
    assert not AccessToken.objects.exists() and not RefreshToken.objects.exists()


def test_others_cannot_touch_a_connection(client, ada, connect, make_user, manager):
    connect(ada)
    connection = Connection.objects.get()
    client.force_login(make_user("eve", *READ))
    assert client.get(reverse("connection_edit", args=[connection.pk])).status_code == 404
    url = reverse("connection_disconnect", args=[connection.pk])
    assert client.post(url).status_code == 404
    assert client.get(reverse("connection_admin")).status_code == 403
    client.force_login(manager)
    assert "Test client" in client.get(reverse("connection_admin")).content.decode()
    assert client.post(url, {"all": "1"}).status_code == 302
    assert not Connection.objects.exists()


def test_the_administrator_sets_the_limit(client, ada, manager):
    assert services.allowed() == set(READ)  # prices need a decision first
    client.force_login(manager)
    client.post(reverse("connection_admin"), {"privileges": ["part.view", "cost.view"]})
    assert services.allowed() == {"part.view", "cost.view"}
    assert AuditEvent.objects.filter(action="connection.policy_changed").count() == 1
    with pytest.raises(PermissionDenied):
        services.set_allowed(manager, ["part.approve"])
    with pytest.raises(PermissionDenied):
        services.set_allowed(ada, READ)
    with pytest.raises(ValidationError):
        services.connect(ada, Application(), "x", [])


def test_reviews_need_a_view_privilege(client, ada, connect):
    AllowedPrivilege.objects.create(privilege="cost.view")
    token = connect(ada, ["cost.view"])["access_token"]
    assert ask(client, token, "tools/list").json()["result"]["tools"] == []
    refused = use(client, token, "my_reviews")
    assert refused["isError"] and "“View parts” or" in refused["content"][0]["text"]


def test_every_tool_only_reads():
    for tool in tools.TOOLS.values():
        assert tool.needs or tool.either
        assert {*tool.needs, *tool.either} <= set(services.POSSIBLE)


# --- The protocol


def current(client, token, method, params=None, version="2026-07-28", **headers):
    meta = {"io.modelcontextprotocol/protocolVersion": version}
    message = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": method,
        "params": {**(params or {}), "_meta": meta},
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "MCP-Protocol-Version": version,
        "Mcp-Method": method,
        **headers,
    }
    return client.post("/mcp", message, "application/json", headers=headers)


def test_current_clients(client, ada, connect):
    token = connect(ada)["access_token"]
    found = current(client, token, "server/discover").json()["result"]
    assert found["resultType"] == "complete" and "2026-07-28" in found["supportedVersions"]
    assert current(client, token, "tools/list").json()["result"]["ttlMs"] == 60_000
    call = {"name": "list_categories", "arguments": {}}
    assert current(client, token, "tools/call", call).status_code == 400
    named = current(client, token, "tools/call", call, **{"Mcp-Name": "list_categories"})
    assert named.json()["result"]["structuredContent"] == {"rows": []}
    encoded = f"=?base64?{base64.b64encode(b'list_categories').decode()}?="
    assert current(client, token, "tools/call", call, **{"Mcp-Name": encoded}).status_code == 200
    wrong = current(client, token, "tools/list", **{"Mcp-Method": "ping"})
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (400, -32020)
    unknown = current(client, token, "tools/list", version="2030-01-01")
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (400, -32022)
    missing = current(client, token, "resources/list")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, -32601)


def test_earlier_clients(client, ada, connect):
    token = connect(ada)["access_token"]
    started = ask(client, token, "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert started["protocolVersion"] == "2025-06-18" and started["serverInfo"]
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/mcp", note, "application/json", headers=headers).status_code == 202
    assert client.get("/mcp", headers=headers).status_code == 405


def test_bad_requests(client, ada, connect):
    token = connect(ada)["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    for body in ("{", "[]", '{"jsonrpc":"2.0","id":1}', '{"jsonrpc":"2.0","id":{},"method":"a"}'):
        response = client.post("/mcp", body, "application/json", headers=headers)
        assert response.status_code == 400 and response.json()["error"]
    assert ask(client, token, "ping", Origin="https://evil.example").status_code == 403
    assert ask(client, token, "ping", Origin=HERE).status_code == 200
    assert ask(client, "wrong", "ping").status_code == 401


@pytest.mark.parametrize(
    ("name", "arguments", "says"),
    [
        ("search_parts", {"limit": 5000}, "limit must be from 1 to 200"),
        ("search_parts", {"limit": True}, "limit must be"),
        ("search_parts", {"nonsense": 1}, "Unknown arguments: nonsense"),
        ("search_parts", {"query": "x" * 201}, "at most 200"),
        ("search_parts", {"query": "\0"}, "query must be"),
        ("search_parts", {"values": {"Pins": "4"}}, "Give the category"),
        ("get_part", {}, "Missing arguments: kpn"),
        ("get_part", {"kpn": "9-9"}, "There is no part"),
        ("where_is_used", {"kpn": "9-9"}, "no BOM contains it"),
        ("search_mpns", {"status": "old"}, "status must be one of: unknown"),
        ("search_mpns", {"custom_made": "yes"}, "must be true or false"),
        ("search_mpns", [], "must be an object"),
        ("get_bom", {}, "Give either product or pcb"),
        ("parts_in_products", {"categories": ["x"]}, "There is no category"),
        ("parts_in_products", {"products": ["x"]}, "There is no product"),
        ("parts_in_products", {"products": "x"}, "must be a list"),
    ],
)
def test_wrong_arguments_are_explained(client, ada, connect, name, arguments, says):
    params = {"name": name, "arguments": arguments}
    result = ask(client, connect(ada)["access_token"], "tools/call", params).json()["result"]
    assert result["isError"] and says in result["content"][0]["text"]


# --- The parts of all products


@pytest.fixture
def drives(ada, make_user):
    """Two drives sharing a board with two connectors, one line without a known number."""
    ben = make_user("ben", "source.approve", "part.view")
    connectors = Category.objects.create(code="1301", name="Connectors")
    resistors = Category.objects.create(code="1102", name="Resistors")
    first = create_part(ada, connectors, description="Header 4 pins")
    create_part(ada, resistors, description="=Resistor")
    item = sources.create_mpn(
        ada,
        manufacturer="Molex",
        mpn="43045-0400",
        datasheet_url="https://example.com/43045.pdf",
        confirmed=True,
    )
    helpers.use(ada, ben, first, item)
    costs.add_offer(ada, item, supplier="Molex", prices="1: 2\n100: 1.5", currency="EUR")

    pcb = products.create_pcb(ada, name="Control")
    revision = products.start_pcb_revision(ada, pcb, name="A")
    bom = "KPN,Qty,Description\n1301-001,2,\n1102-001,5,\n,1,Mystery plug\n1301-999,1,Old plug\n"
    products.upload_bom(ada, revision, SimpleUploadedFile("bom.csv", bom.encode()))
    for name, amount in (("MV 10", 1), ("MV 20", 2)):
        product = products.create_product(ada, name=name, tags=["Drives"])
        products.add_pcb(ada, product, pcb, quantity=amount)
    products.create_product(ada, name="Empty", tags=["Drives"])
    products.add_part(ada, product, "1102-001")  # MV 20, not on a PCB


def test_all_connectors_in_all_products(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    result = use(client, token, "parts_in_products", categories=["connector"])
    answer = result["structuredContent"]
    assert json.loads(result["content"][0]["text"]) == answer
    assert answer["total"] == 1
    row = answer["rows"][0]
    assert row["kpn"] == "1301-001"
    assert row["quantity_in_one"] == {"MV 10": "2", "MV 20": "4"}
    assert row["mpns"][0]["datasheet"] == "https://example.com/43045.pdf"
    assert "price" not in row and answer["prices"] == "not allowed"
    missing = answer["could_be_missing"]
    assert missing["products_without_bom"] == ["Empty"]
    assert missing["bom_lines_without_known_part_total"] == 2
    assert answer["counted_from_drafts"] == [
        "Control revision A in MV 10",
        "Control revision A in MV 20",
    ]
    plug = missing["bom_lines_without_known_part"][0]
    assert plug["description"] == "Mystery plug" and plug["products"] == ["MV 10", "MV 20"]


def test_prices_when_the_administrator_allows_them(client, ada, connect, drives):
    AllowedPrivilege.objects.create(privilege="cost.view")
    token = connect(ada, [*READ, "cost.view"])["access_token"]
    # 50 of both drives need 300 connectors, so the price from 100 pieces counts.
    answer = use(client, token, "parts_in_products", categories=["1301"], units=50)
    price = answer["structuredContent"]["rows"][0]["price"]
    assert (price["price_for_one"], price["at_quantity"]) == ("1.5", "300")
    cost = use(client, token, "bom_cost", product="MV 10", units=1)["structuredContent"]
    assert cost["parts_for_one"] == "4.00" and cost["lines_without_price"] == 3


def test_every_other_tool_answers(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    calls = [
        ("list_categories", {}),
        ("search_parts", {"query": "header", "category": "1301"}),
        ("get_part", {"kpn": "1301-001"}),
        ("search_mpns", {"query": "molex"}),
        ("parts_at_risk", {}),
        ("list_pcbs", {"query": "control"}),
        ("my_reviews", {}),
        ("list_products", {"query": "drives", "limit": 2}),
        ("get_bom", {"product": "mv 20"}),
        ("get_bom", {"pcb": "control", "revision": "a"}),
        ("where_is_used", {"kpn": "1301-001"}),
        ("check_bom_health", {"pcb": "Control"}),
    ]
    answers = {}
    for name, arguments in calls:
        result = use(client, token, name, **arguments)
        assert not result["isError"], result
        answers[name] = result["structuredContent"]
    assert answers["list_products"]["next_offset"] == 2
    assert {name for name, _ in calls} | {"parts_in_products", "bom_cost"} == set(tools.TOOLS) - {
        "compare_pcb_revisions"
    }
    assert answers["search_mpns"]["rows"][0]["approved_for_parts"] == ["1301-001"]
    assert "may not see prices" in answers["search_mpns"]["rows"][0]["offers"]
    assert "distributor_prices" not in answers["search_mpns"]["rows"][0]
    assert answers["list_pcbs"]["rows"][0]["in_products"] == {"MV 10": 1, "MV 20": 2}
    assert answers["where_is_used"]["rows"][0]["products"] == {"MV 10": "2", "MV 20": "4"}
    assert answers["check_bom_health"]["total"] > 0
    other = {"kpn": "1102-001", "description": "=Resistor", "quantity": "1"}
    bom = use(client, token, "get_bom", product="MV 20")["structuredContent"]
    assert bom["other_parts"] == [other]
    used = use(client, token, "where_is_used", kpn="1102-001")["structuredContent"]
    assert used["directly_in_products"] == {"MV 20": "1"} and used["discontinued"] == []


def test_the_number_of_queries_does_not_grow(ada, drives, django_assert_max_num_queries):
    with django_assert_max_num_queries(20):
        rows = used_parts(Product.objects.all()).rows
        add_details(rows)
        add_prices(rows, 100)
        assert [str(item) for row in rows for item in row.items]
        assert any(row.price for row in rows)


def test_a_page_of_parts_has_the_same_prices_as_the_whole_list(client, ada, connect, drives):
    AllowedPrivilege.objects.create(privilege="cost.view")
    token = connect(ada, [*READ, "cost.view"])["access_token"]

    def rows(**arguments):
        return use(client, token, "parts_in_products", **arguments)["structuredContent"]["rows"]

    every = rows()
    assert len(every) > 1 and any(row["price"] for row in every)
    assert [rows(limit=1, offset=number)[0] for number in range(len(every))] == every


def test_unreadable_requests_get_an_answer(client, ada, connect):
    headers = {"Authorization": f"Bearer {connect(ada)['access_token']}"}
    broken = '{"jsonrpc":"2.0","id":1,"method":"ping","params":{"a":"\\ud800"}}'
    for body, status in ((broken, 400), ("[" * 100_000, 400), ("x" * 3_000_000, 413)):
        response = client.post("/mcp", body, "application/json", headers=headers)
        assert response.status_code == status and response.json()["error"]["message"]


def test_discontinued_products_are_left_out_and_named(client, ada, connect, drives):
    Product.objects.filter(name="MV 20").update(lifecycle="discontinued")
    token = connect(ada)["access_token"]

    def parts(**arguments):
        result = use(client, token, "parts_in_products", categories=["1301"], **arguments)
        answer = result["structuredContent"]
        return list(answer["rows"][0]["quantity_in_one"]), answer["discontinued_left_out"]

    assert parts() == (["MV 10"], ["MV 20"])
    assert parts(include_discontinued=True) == (["MV 10", "MV 20"], [])
    assert parts(products=["MV 20"]) == (["MV 20"], [])  # asked for by name


def test_searching_mpns(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    sources.create_mpn(
        ada,
        manufacturer="Vishay",
        mpn="ZZ-0603",
        description="Coil",
        custom_made=True,
        confirmed=True,
    )
    coil = ManufacturerPart.objects.filter(mpn="ZZ-0603")
    coil.update(status="obsolete", rohs="not_compliant")

    def found(**arguments):
        rows = use(client, token, "search_mpns", **arguments)["structuredContent"]["rows"]
        return [row["mpn"] for row in rows]

    assert found() == ["43045-0400", "ZZ-0603"]
    for wanted in ("0603", "vishay", "coil"):
        assert found(query=wanted) == ["ZZ-0603"]
    assert found(status="obsolete") == found(rohs="not_compliant") == ["ZZ-0603"]
    assert found(custom_made=True) == ["ZZ-0603"] and found(custom_made=False) == ["43045-0400"]


def test_an_mpn_has_its_offers_and_kept_distributor_prices(
    client, ada, connect, drives, monkeypatch
):
    monkeypatch.setitem(CONNECTIONS, "digikey", None)  # connected, but never asked
    AllowedPrivilege.objects.create(privilege="cost.view")
    item = ManufacturerPart.objects.get()
    provider, _ = Provider.objects.update_or_create(
        code="digikey", defaults={"name": "DigiKey", "enabled": True, "cache_hours": 24}
    )
    offer = {"sku": "WM-1", "stock": 5, "currency": "USD", "breaks": [[1, "2.10"]]}
    CachedPrice.objects.create(
        provider=provider, manufacturer_part=item, offers=[offer], fetched_at=timezone.now()
    )
    token = connect(ada, [*READ, "cost.view"])["access_token"]
    row = use(client, token, "search_mpns", query="43045")["structuredContent"]["rows"][0]
    assert row["offers"][0]["price_from_quantity"] == {"1": "2", "100": "1.5"}
    assert row["distributor_prices"][0]["price_from_quantity"] == {"1": "2.10"}
    part = use(client, token, "get_part", kpn="1301-001")["structuredContent"]["mpns"][0]
    assert part["offers"] == row["offers"]
    assert part["distributor_prices"] == row["distributor_prices"]


def test_parts_at_risk_name_their_products(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    assert use(client, token, "parts_at_risk")["structuredContent"]["total"] == 0
    ManufacturerPart.objects.update(status="last_buy")
    Product.objects.filter(name="MV 20").update(lifecycle="discontinued")
    row = use(client, token, "parts_at_risk")["structuredContent"]["rows"][0]
    assert (row["kpn"], row["active_mpns_left"]) == ("1301-001", 0)
    assert row["mpns"][0]["being_discontinued"] is True
    assert row["products"] == {"MV 10": "2"} and row["discontinued_products"] == ["MV 20"]


def test_comparing_pcb_revisions(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    pcb = Pcb.objects.get()
    alone = use(client, token, "compare_pcb_revisions", pcb="control")
    assert alone["isError"] and "no release before" in alone["content"][0]["text"]
    PcbRevision.objects.update(state="released", released_at=timezone.now())
    second = products.start_pcb_revision(ada, pcb, name="B", notes="More pins")
    bom = "KPN,Qty,References\n1301-001,3,X1 X2 X3\n1102-009,1,R1\n"
    products.upload_bom(ada, second, SimpleUploadedFile("bom.csv", bom.encode()))
    asked = {"pcb": "Control", "revision": "b", "compare_with": "a"}
    answer = use(client, token, "compare_pcb_revisions", **asked)["structuredContent"]
    assert (answer["from_revision"], answer["to_revision"]) == ("A", "B")
    assert answer["what_is_new"] == "More pins"
    changes = [(row["change"], row["kpn"]) for row in answer["rows"]]
    assert ("added", "1102-009") in changes and ("deleted", "1102-001") in changes
    changed = next(row for row in answer["rows"] if row["change"] == "changed")
    assert (changed["quantity_before"], changed["quantity_after"]) == ("2", "3")
    same = use(client, token, "compare_pcb_revisions", pcb="Control", compare_with="A")
    assert same["isError"] and "two different" in same["content"][0]["text"]


def test_what_was_last_paid(client, ada, connect, drives):
    AllowedPrivilege.objects.create(privilege="cost.view")
    PcbRevision.objects.update(state="released", released_at=timezone.now())
    bought = {"supplier": "EMS One", "quantity": 50, "currency": "EUR"}
    first = PcbRevision.objects.get()
    costs.add_purchase(ada, first, price="41.5", ordered_on=date(2026, 1, 5), **bought)
    costs.add_purchase(ada, first, price="39", ordered_on=date(2026, 6, 5), **bought)
    second = products.start_pcb_revision(ada, first.pcb, name="B")
    PcbRevision.objects.filter(pk=second.pk).update(state="released", released_at=timezone.now())
    token = connect(ada, [*READ, "cost.view"])["access_token"]
    paid = use(client, token, "bom_cost", product="MV 20")["structuredContent"]["last_paid"]
    assert [(row["revision"], row["price_for_one_board"]) for row in paid] == [("A", "39")]
    newer = use(client, token, "bom_cost", pcb="Control", revision="B")["structuredContent"]
    assert newer["last_paid"] == []


def test_reviews_show_only_what_the_connection_may_see(client, connect, drives, make_user):
    eve = make_user("eve", "part.view", "product.view", "source.approve", "product.release")
    cleo = make_user("cleo", "source.draft", "part.view", "product.edit", "product.view")
    item = sources.create_mpn(cleo, manufacturer="Vishay", mpn="NEW-1", confirmed=True)
    reviews.send(cleo, item, item.version)
    board = PcbRevision.objects.get()
    reviews.send(cleo, board, board.version)

    def waiting(user, privileges):
        token = connect(user, privileges)["access_token"]
        return use(client, token, "my_reviews")["structuredContent"]

    both = [row["what"] for row in waiting(eve, READ)["waiting_for_me"]]
    assert both == ["Vishay NEW-1", "Control revision A"]
    board_row = waiting(eve, READ)["waiting_for_me"][1]
    assert board_row["bom_problems"] == {
        "Not approved": 2,
        "No part number": 1,
        "Unknown number": 1,
    }
    parts_only = waiting(eve, ["part.view"])
    assert [row["what"] for row in parts_only["waiting_for_me"]] == ["Vishay NEW-1"]
    assert parts_only["waiting_for_me"][0]["review"].startswith(f"{HERE}/reviews/mpn/")
    own = waiting(cleo, READ)
    assert own["waiting_for_me"] == [] and own["my_open_work"][0]["what"] == "Vishay NEW-1"


def test_more_mpns_need_no_more_queries(ada, drives, django_assert_max_num_queries):
    for number in range(12):
        sources.create_mpn(ada, manufacturer="Vishay", mpn=f"MANY{number}00", confirmed=True)
    with django_assert_max_num_queries(12):
        assert tools.call(ada, "search_mpns", {"query": "many"})["total"] == 12


def test_parts_without_an_approved_mpn_are_at_risk(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    item = helpers.ready(
        sources.create_mpn(ada, manufacturer="Vishay", mpn="NEW-1", confirmed=True)
    )
    sources.propose_source(ada, Part.objects.get(kpn="1102-001"), item)
    found = use(client, token, "parts_at_risk")["structuredContent"]
    assert found["total"] == 0 and found["parts_without_approved_mpn_total"] == 1
    row = found["parts_without_approved_mpn"][0]
    assert row["kpn"] == "1102-001" and row["products"] == {"MV 10": "5", "MV 20": "11"}
    assert row["mpns_waiting_for_approval"] == ["Vishay NEW-1"]
    assert found["bom_lines_without_known_part_total"] == 2

    listed = use(client, token, "parts_in_products", categories=["1102"])["structuredContent"]
    assert listed["rows"][0]["mpns_waiting_for_approval"] == ["Vishay NEW-1"]
    part = use(client, token, "get_part", kpn="1102-001")["structuredContent"]["mpns"][0]
    assert part["mpn_approval"] == "Approved"
    assert part["approval_for_this_part"] == "Waiting for approval"
    assert part["decided_with_revision"] == 1
    mpn = use(client, token, "search_mpns", query="NEW-1")["structuredContent"]["rows"][0]
    assert (mpn["approved_for_parts"], mpn["waiting_for_parts"]) == ([], ["1102-001"])

    Product.objects.update(lifecycle="discontinued")  # nothing has to be bought any more
    found = use(client, token, "parts_at_risk")["structuredContent"]
    assert found["parts_without_approved_mpn"] == []


def test_bom_lines_without_a_description_show_the_part(client, ada, connect, drives):
    token = connect(ada)["access_token"]
    rows = use(client, token, "get_bom", pcb="Control")["structuredContent"]["rows"]
    texts = {row["kpn"]: row["description"] for row in rows}
    assert texts["1301-001"] == "Header 4 pins"
    assert texts["1301-999"] == "Old plug" and texts[None] == "Mystery plug"


def test_a_review_says_what_it_changes(client, ada, connect, drives, make_user):
    eve = make_user("eve", "part.view", "part.approve", "source.approve")
    cleo = make_user("cleo", "part.view", "part.draft", "part.submit", "source.draft")
    part = Part.objects.get(kpn="1301-001")
    first = part.revisions.get()
    PartRevision.objects.filter(pk=first.pk).update(
        state="approved", decided_at=timezone.now(), decided_by=eve
    )
    Part.objects.filter(pk=part.pk).update(current=first)
    part.refresh_from_db()
    second = start_revision(cleo, part, change_reason="Longer pins")
    edit_draft(cleo, second, second.version, description="Header 6 pins", notes="")
    second.refresh_from_db()
    item = helpers.ready(
        sources.create_mpn(cleo, manufacturer="Vishay", mpn="NEW-1", confirmed=True)
    )
    sources.propose_source(cleo, part, item)
    reviews.send(cleo, second, second.version)
    token = connect(eve, ["part.view"])["access_token"]
    row = use(client, token, "my_reviews")["structuredContent"]["waiting_for_me"][0]
    change = {"what": "Description", "before": "Header 4 pins", "after": "Header 6 pins"}
    assert row["changes"] == [change] and row["reason"] == "Longer pins"
    assert row["mpns_already_in_use"] == ["Molex 43045-0400"]
    assert [new["mpn"] for new in row["new_mpns"]] == ["Vishay NEW-1"]
