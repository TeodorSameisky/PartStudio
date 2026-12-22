import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, RefreshToken

from accounts.models import UserRole
from audit.models import AuditEvent
from connections import oauth, services, tools
from connections.models import AllowedPrivilege, Connection
from costs import services as costs
from parts.models import Category
from parts.services import create_part
from products import services as products
from products.parts_list import as_csv, used_parts
from sources import services as sources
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


def test_every_tool_only_reads():
    for tool in tools.TOOLS.values():
        assert set(tool.needs) <= set(services.POSSIBLE)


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
        ("get_bom", {}, "Give either product or pcb"),
        ("parts_in_products", {"categories": ["x"]}, "There is no category"),
        ("parts_in_products", {"products": ["x"]}, "There is no product"),
        ("parts_in_products", {"products": "x"}, "must be a list"),
    ],
)
def test_wrong_arguments_are_explained(client, ada, connect, name, arguments, says):
    result = use(client, connect(ada)["access_token"], name, **arguments)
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
    assert missing["not_released"]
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
        ("find_mpn", {"mpn": "43045"}),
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
    assert answers["find_mpn"]["rows"][0]["approved_for"] == ["1301-001"]
    assert "may not see prices" in answers["find_mpn"]["rows"][0]["offers"]
    assert answers["where_is_used"]["rows"][0]["products"] == {"MV 10": "2", "MV 20": "4"}
    assert answers["check_bom_health"]["total"] > 0
    other = {"kpn": "1102-001", "description": "=Resistor", "quantity": "1"}
    bom = use(client, token, "get_bom", product="MV 20")["structuredContent"]
    assert bom["other_parts"] == [other]
    used = use(client, token, "where_is_used", kpn="1102-001")["structuredContent"]
    assert used["directly_in_products"] == {"MV 20": "1"}


def test_the_page_and_the_file(client, ada, drives, make_user):
    client.force_login(ada)
    page = client.get(reverse("parts_list"), {"category": "1301"}).content.decode()
    assert "1301-001" in page and "Mystery plug" in page and "1102-001" not in page
    response = client.get(reverse("parts_list_csv"), {"q": "resistor"})
    text = response.content.decode("utf-8-sig")
    assert "'=Resistor" in text and "5,11" in text
    german = client.get(
        reverse("parts_list_csv"), {"category": "1301"}, headers={"Accept-Language": "de-DE,de"}
    )
    assert ";1,5;Molex" in german.content.decode()
    client.force_login(make_user("eve", *READ))
    page = client.get(reverse("parts_list"), {"category": "1301"}).content.decode()
    assert "Molex" in page and "EUR" not in page and "Download" not in page
    assert client.get(reverse("parts_list_csv"), {"category": "1301"}).status_code == 403


def test_the_number_of_queries_does_not_grow(ada, drives, django_assert_max_num_queries):
    from products.models import Product

    with django_assert_max_num_queries(15):
        as_csv(used_parts(Product.objects.all(), prices=True))
