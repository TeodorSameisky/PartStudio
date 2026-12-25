"""Lists need the same number of queries, however many rows they show."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.pricing.models import OfferKind
from partstudio.domain.pricing.offers import OfferDetails, add_offer
from partstudio.domain.products.products import ProductDetails, add_part, add_pcb, create_product
from partstudio.platform.reviews.steps import comment, submit
from tests import world
from tests.interfaces.api.client import Api


@pytest.fixture
def grow(ada, ben, boss, resistors):
    """Adds one of everything, all connected with each other."""
    parameter = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω")
    board = world.new_board(ada, "Main", "A", {"9999-001": 1})
    main = create_product(ada, ProductDetails("Main product"))
    details = OfferDetails("Vishay", "EUR", OfferKind.OFFER)

    def grow(number: int) -> None:
        name = f"No {number}"
        part = world.approved_part(ada, ben, resistors, name, {parameter.pk: "1k"})
        item = world.approved_mpn(ada, ben, f"MPN{number}", f"Maker {number}", status="nrnd")
        world.use_mpn(ada, ben, part, item)
        add_offer(ada, item, details, prices=[(1, "0.1")])
        lines = {row.kpn: 1 for row in board.lines.all()} | {part.kpn: number}
        board.refresh_from_db()
        world.upload_bom(ada, board, board.version, "b.csv", world.file(world.bom_text(lines)))
        product = create_product(ada, ProductDetails(name, "active", (name,)))
        add_pcb(ada, product, world.released_board(ada, ben, name, "A", {part.kpn: 1}).pcb)
        add_part(ada, product, part.kpn)
        add_part(ada, main, part.kpn)
        waiting = world.change(ada, part, description=f"{name} changed")
        comment(ada, submit(ada, waiting, waiting.version, to=ben), "Please look")
        world.new_mpn(ada, f"NEW{number}", f"Maker {number}")

    grow.board, grow.main = board, main  # type: ignore[attr-defined]
    return grow


def test_lists_do_not_need_a_query_per_row(ada, ben, boss, make_user, grow) -> None:
    admin = make_user("admin", "audit.view", "part.view", "product.view", "user.manage")
    board, main = f"/pcb-revisions/{grow.board.pk}", f"/products/{grow.main.pk}"
    lists = "parts mpns manufacturers products pcbs categories tags reviews reviews/count"
    insights = "parts-at-risk parts-without-mpn checks-due"
    pages = {
        ada: [
            *(f"/{name}" for name in f"{lists} price-lists search?q=No".split()),
            *(f"/sustaining/{name}" for name in insights.split()),
            *(f"{address}/{name}" for address in (board, main) for name in ("health", "cost")),
            *(board, f"{board}/bom", f"{board}/comparison", main, f"{main}/history"),
        ],
        ben: ["/reviews", "/reviews/count"],
        admin: ["/audit-events?page_size=200", "/people", "/roles", "/ai-clients", "/group-roles"],
    }

    def count() -> dict[str, int]:
        found = {}
        for user, paths in pages.items():
            person = Api(user)
            person.get("/session")
            for path in paths:
                with CaptureQueriesContext(connection) as queries:
                    person.client.get(f"/api/v1{path}")
                found[f"{user} {path}"] = len(queries)
        return found

    for number in (1, 2):
        grow(number)
    few = count()
    for number in (3, 4, 5):
        grow(number)
    many = count()
    more = {path: (few[path], many[path]) for path in few if many[path] > few[path]}
    assert more == {}
    assert max(many.values()) <= 30, many
