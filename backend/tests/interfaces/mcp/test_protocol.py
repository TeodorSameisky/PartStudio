"""The endpoint itself: versions, errors, and what a connection may see."""

import base64
from typing import Any

import pytest

from partstudio.interfaces.mcp.registry import tools
from partstudio.platform.connections.models import AllowedPrivilege, Connection
from partstudio.platform.connections.rules import PREPARING, READING
from partstudio.platform.identity.models import RoleAssignment
from tests.oauth_client import HERE

META = "io.modelcontextprotocol/protocolVersion"


def current(client: Any, method: str, params: Any = None, version="2026-07-28", **headers) -> Any:
    """A request of a client of the current version, which describes itself in the headers."""
    message = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": method,
        "params": {**(params or {}), "_meta": {META: version}},
    }
    return client.send(
        message, **{"MCP-Protocol-Version": version, "Mcp-Method": method, **headers}
    )


def error_of(response: Any) -> tuple[int, int]:
    return response.status_code, response.json()["error"]["code"]


# --- Sign-in ---------------------------------------------------------------


def test_a_client_without_a_token_learns_where_to_sign_in(client, db) -> None:
    response = client.post("/mcp", "{}", "application/json")
    assert response.status_code == 401
    where = f'resource_metadata="{HERE}/.well-known/oauth-protected-resource/mcp"'
    assert where in response["WWW-Authenticate"] and "error" not in response["WWW-Authenticate"]
    wrong = client.post("/mcp", "{}", "application/json", headers={"Authorization": "Bearer x"})
    assert wrong.status_code == 401 and 'error="invalid_token"' in wrong["WWW-Authenticate"]


def test_every_limit_counts_on_every_call(ada, signed_in) -> None:
    ai = signed_in(ada)

    def names() -> set[str]:
        return {one["name"] for one in ai.ask("tools/list").json()["result"]["tools"]}

    assert {"parts_in_products", "search_parts", "get_bom"} <= names()
    assert "bom_cost" not in names()  # not allowed by the administrator
    assert "the privilege “View offers, price lists and BOM costs”." in ai.refused(
        "bom_cost", pcb="x"
    )
    AllowedPrivilege.objects.filter(privilege="product.view").delete()
    assert "search_parts" in names() and "get_bom" not in names()
    RoleAssignment.objects.filter(user=ada).delete()
    assert names() == set()
    Connection.objects.all().delete()
    assert ai.ask("ping").status_code == 401


def test_a_deactivated_person_is_out(ada, signed_in) -> None:
    ai = signed_in(ada)
    ada.is_active = False
    ada.save()
    assert ai.ask("ping").status_code == 401


def test_what_a_tool_needs() -> None:
    """That none can send or approve is a rule for imports, see pyproject.toml."""
    reading = {choice.privilege for choice in READING}
    for tool in tools.values():
        assert tool.description and (tool.needs or tool.either)
        writes = [choice for choice in PREPARING if choice.privilege in tool.needs]
        assert {*tool.needs, *tool.either} <= {*reading, *(one.privilege for one in writes)}
        assert all(one.needs in tool.needs for one in writes)
        assert bool(writes) == tool.effect.writes == (not tool.hints["readOnlyHint"])
    assert {name for name, tool in tools.items() if tool.effect.writes} == {
        *("create_part", "change_part", "create_mpn", "change_mpn", "propose_mpn"),
        *("choose_cad_data", "upload_cad_data", "start_pcb_revision", "change_pcb_revision"),
    }


def test_clients_know_what_a_tool_does(ai) -> None:
    """Many ask the person before a tool that changes something."""
    listed = ai.ask("tools/list").json()["result"]["tools"]
    hints = {one["name"]: one["annotations"] for one in listed}
    reads = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
    assert hints["get_part"] == reads
    assert hints["fetch_distributor_prices"] == {**reads, "openWorldHint": True}
    assert hints["create_part"] == {**reads, "readOnlyHint": False}
    assert hints["change_part"] == {**reads, "readOnlyHint": False, "destructiveHint": True}
    order = [one["readOnlyHint"] for one in hints.values()]
    assert order == sorted(order, reverse=True)


def test_a_client_learns_whether_it_can_prepare_something(ada, viewer, ai, signed_in) -> None:
    def told(client: Any) -> str:
        text: str = current(client, "server/discover").json()["result"]["instructions"]
        return text

    assert "All tools only read." in told(signed_in(viewer))
    assert "They only prepare drafts" in told(ai) and "only read" not in told(ai)


# --- Versions of the protocol ----------------------------------------------


def test_current_clients(ada, signed_in) -> None:
    ai = signed_in(ada)
    found = current(ai, "server/discover").json()["result"]
    assert found["resultType"] == "complete" and "2026-07-28" in found["supportedVersions"]
    assert current(ai, "tools/list").json()["result"]["ttlMs"] == 60_000
    call = {"name": "list_categories", "arguments": {}}
    assert current(ai, "tools/call", call).status_code == 400
    named = current(ai, "tools/call", call, **{"Mcp-Name": "list_categories"})
    assert named.json()["result"]["structuredContent"]["rows"] == []
    encoded = f"=?base64?{base64.b64encode(b'list_categories').decode()}?="
    assert current(ai, "tools/call", call, **{"Mcp-Name": encoded}).status_code == 200
    assert error_of(current(ai, "tools/list", **{"Mcp-Method": "ping"})) == (400, -32020)
    assert error_of(current(ai, "tools/list", version="2030-01-01")) == (400, -32022)
    assert error_of(current(ai, "resources/list")) == (404, -32601)


def test_earlier_clients(ada, client, signed_in) -> None:
    ai = signed_in(ada)
    started = ai.ask("initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert started["protocolVersion"] == "2025-06-18" and started["serverInfo"]
    unknown = ai.ask("initialize", {"protocolVersion": "2020-01-01"}).json()["result"]
    assert unknown["protocolVersion"] == "2025-11-25"
    note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert ai.send(note).status_code == 202
    headers = {"Authorization": f"Bearer {ai.token}"}
    assert client.get("/mcp", headers=headers).status_code == 405
    assert ai.ask("resources/list").json()["error"]["code"] == -32601


def test_bad_requests(ada, signed_in) -> None:
    ai = signed_in(ada)
    for body in ("{", "[]", '{"jsonrpc":"2.0","id":1}', '{"jsonrpc":"2.0","id":{},"method":"a"}'):
        response = ai.send(body)
        assert response.status_code == 400 and response.json()["error"]
    broken = '{"jsonrpc":"2.0","id":1,"method":"ping","params":{"a":"\\ud800"}}'
    for body, status in ((broken, 400), ("[" * 100_000, 400), ("x" * 6_000_000, 413)):
        response = ai.send(body)
        assert response.status_code == status and response.json()["error"]["message"]
    assert ai.ask("tools/call", {"name": "delete_part"}).json()["error"]["code"] == -32602


def test_other_web_pages_cannot_use_it(ada, signed_in) -> None:
    ai = signed_in(ada)
    assert ai.ask("ping", Origin="https://evil.example").status_code == 403
    assert ai.ask("ping", Origin=HERE).status_code == 200


def test_a_failure_does_not_tell_details(ada, signed_in, monkeypatch, caplog) -> None:
    def fail(*args: object, **options: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("partstudio.interfaces.mcp.parts.find_mpns", fail)
    response = signed_in(ada).ask("tools/call", {"name": "search_mpns", "arguments": {}})
    assert error_of(response) == (500, -32603) and "secret" not in response.content.decode()
    assert "secret detail" in caplog.text


# --- Arguments -------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "arguments", "says"),
    [
        ("search_parts", {"limit": 5000}, "limit: Input should be less than or equal to 200"),
        ("search_parts", {"limit": True}, "limit: Input should be a valid integer"),
        ("search_parts", {"limit": "5"}, "limit: Input should be a valid integer"),
        ("search_parts", {"nonsense": 1}, "nonsense: Extra inputs are not permitted"),
        ("get_part", {"number": "1102-001"}, "kpn: Field required. number: Extra inputs are not"),
        ("get_part", {"number": "1102-001"}, "This tool takes: kpn."),
        ("search_parts", {"query": "x" * 201}, "at most 200 characters"),
        ("search_parts", {"query": "\0"}, "a character that cannot be used"),
        ("search_parts", {"values": {"Pins": "4"}}, "Give the category"),
        ("search_parts", {"category": "1102", "values": {"Pins": "4"}}, "no parameter “Pins”"),
        ("search_parts", {"category": "1102", "values": {"power": "x"}}, "Power: "),
        ("search_parts", {"status": "old"}, "status: Input should be 'approved'"),
        ("get_part", {}, "kpn: Field required"),
        ("get_part", {"kpn": "9-9"}, "There is no part"),
        ("where_is_used", {"kpn": "9-9"}, "no BOM contains it"),
        ("search_mpns", {"status": "old"}, "status: Input should be 'unknown'"),
        ("search_mpns", {"custom_made": "yes"}, "should be a valid boolean"),
        ("search_mpns", [], "must be an object"),
        ("get_bom", {}, "Give either product or pcb"),
        ("get_bom", {"pcb": "x"}, "There is no PCB"),
        ("parts_in_products", {"categories": ["x"]}, "There is no category"),
        ("parts_in_products", {"products": ["x"]}, "There is no product"),
        ("parts_in_products", {"products": "x"}, "should be a valid array"),
    ],
)
def test_wrong_arguments_are_explained(
    ada, boss, resistors, signed_in, name, arguments, says
) -> None:
    from partstudio.domain.parts.parameters import save_parameter

    save_parameter(boss, resistors, name="Power", kind="number", unit="W")
    result = signed_in(ada).call(name, arguments)
    assert result["isError"] and says in result["content"][0]["text"], result


def test_schemas_are_simple(ai) -> None:
    listed = ai.ask("tools/list").json()["result"]["tools"]
    assert len(listed) == len(tools)
    assert "$ref" not in str(listed) and "$defs" not in str(listed)
    schemas = {one["name"]: one["inputSchema"] for one in listed}
    assert schemas["get_part"]["required"] == ["kpn"]
    assert schemas["search_parts"]["properties"]["limit"]["maximum"] == 200
    assert "nrnd" in str(schemas["search_mpns"]["properties"]["status"])
    assert schemas["list_categories"]["properties"] == {}


def test_schemas_say_all_about_an_argument(ai) -> None:
    listed = ai.ask("tools/list").json()["result"]["tools"]
    for one in listed:
        arguments = tools[one["name"]].arguments
        for name, field in arguments.model_fields.items():
            shown = one["inputSchema"]["properties"][name]
            assert field.description is None or shown["description"] == field.description
            if not field.is_required() and field.default_factory is None:
                assert shown["default"] == field.default, (one["name"], name)


def test_empty_arguments_are_like_missing_ones(ada, signed_in) -> None:
    found = signed_in(ada).use("search_mpns", query=None, status=None, limit=None)
    assert found == {"total": 0, "rows": []}
