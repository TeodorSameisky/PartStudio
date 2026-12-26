"""An AI client that is signed in, and two drives that share a board."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from partstudio.domain.parts.categories import create_category
from partstudio.domain.pricing.offers import OfferDetails, add_offer
from partstudio.domain.products.models import Product
from partstudio.domain.products.products import ProductDetails, add_part, add_pcb, create_product
from partstudio.platform.connections.models import AllowedPrivilege
from partstudio.platform.connections.rules import POSSIBLE
from tests import world
from tests.oauth_client import READ, connect

DRIVE_BOM = "KPN,Qty,Description\n1301-001,2,\n1102-001,5,\n,1,Mystery plug\n1301-999,1,Old plug\n"


class Client:
    """Speaks JSON-RPC to the endpoint, like a client of an earlier version."""

    def __init__(self, client: Any, token: str) -> None:
        self.client, self.token = client, token

    def send(self, body: Any, **headers: str) -> Any:
        headers = {"Authorization": f"Bearer {self.token}", **headers}
        return self.client.post("/mcp", body, "application/json", headers=headers)

    def ask(self, method: str, params: dict[str, Any] | None = None, **headers: str) -> Any:
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        return self.send(message, **headers)

    def call(self, name: str, arguments: Any) -> dict[str, Any]:
        """The result of a tool, also if it is an error for the AI model."""
        response = self.ask("tools/call", {"name": name, "arguments": arguments})
        assert response.status_code == 200, response.content
        found: dict[str, Any] = response.json()["result"]
        return found

    def use(self, name: str, /, **arguments: Any) -> dict[str, Any]:
        """The answer of a tool, which has to work."""
        result = self.call(name, arguments)
        assert not result["isError"], result
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        answer: dict[str, Any] = result["structuredContent"]
        return answer

    def refused(self, name: str, /, **arguments: Any) -> str:
        result = self.call(name, arguments)
        assert result["isError"], result
        text: str = result["content"][0]["text"]
        return text


@pytest.fixture
def signed_in(client) -> Callable[..., Client]:
    def signed_in(user: Any, privileges: Any = READ) -> Client:
        return Client(client, connect(client, user, privileges)["access_token"])

    return signed_in


@pytest.fixture
def with_prices(db) -> tuple[str, ...]:
    """The administrator lets AI clients see prices."""
    AllowedPrivilege.objects.create(privilege="cost.view")
    return (*READ, "cost.view")


@pytest.fixture
def ai(ada, signed_in) -> Client:
    """The client of an engineer who lets it prepare everything that is possible."""
    AllowedPrivilege.objects.bulk_create(
        [AllowedPrivilege(privilege=one.privilege) for one in POSSIBLE], ignore_conflicts=True
    )
    return signed_in(ada, [one.privilege.value for one in POSSIBLE])


@pytest.fixture
def drives(ada, ben, boss, resistors) -> dict[str, Product]:
    """MV 10 has one control board, MV 20 has two and a resistor that is not on a board."""
    connectors = create_category(boss, code="1301", name="Connectors")
    header = world.approved_part(ada, ben, connectors, "Header 4 pins")
    world.new_part(ada, resistors, "=Resistor")
    item = world.approved_mpn(
        ada, ben, "43045-0400", "Molex", datasheet_url="https://example.com/43045.pdf"
    )
    world.use_mpn(ada, ben, header, item)
    add_offer(ada, item, OfferDetails("Molex", "EUR"), prices=[(1, "2"), (100, "1.5")])
    board = world.new_board(ada, "Control", "A", DRIVE_BOM)
    found = {}
    for name, amount in (("MV 10", 1), ("MV 20", 2)):
        found[name] = create_product(ada, ProductDetails(name, tags=("Drives",)))
        add_pcb(ada, found[name], board.pcb, quantity=amount)
    found["Empty"] = create_product(ada, ProductDetails("Empty", tags=("Drives",)))
    add_part(ada, found["MV 20"], "1102-001")
    return found
