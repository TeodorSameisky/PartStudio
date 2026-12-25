"""Search, health and sustaining."""

import pytest

from partstudio.domain.products.products import ProductDetails, add_pcb, create_product
from tests import world
from tests.interfaces.api.client import Api


@pytest.fixture
def drive(ada, ben, part):
    """A product with a board that has a part without an approved MPN."""
    board = world.released_board(ada, ben, "Control", "A", {part.kpn: 1})
    product = create_product(ada, ProductDetails("Drive", "active"))
    add_pcb(ada, product, board.pcb, quantity=1)
    return product


def test_search(ada, nobody, drive, part) -> None:
    person = Api(ada)
    found = person.get("/search", q="resis")
    assert [(area["area"], area["total"]) for area in found["areas"]] == [("parts", 1)]
    assert found["areas"][0]["items"][0]["link"] == f"/parts/{part.kpn}"
    assert person.get("/search", q=part.kpn)["only"] == f"/parts/{part.kpn}"
    assert person.get("/search", q="drive")["only"] == f"/products/{drive.pk}"
    assert person.get("/search") == {"areas": [], "only": None}
    assert Api(nobody).get("/search", q="resis")["areas"] == []


def test_health(ada, drive, part) -> None:
    person = Api(ada)
    found = person.get(f"/products/{drive.pk}/health")
    assert found["parts"] == 1 and [line["kpn"] for line in found["lines"]] == [part.kpn]
    assert found["lines"][0]["problems"][0]["topic"] == "mpn"
    assert {one["topic"]: one["problems"] for one in found["summaries"]}["mpn"] == 1
    revision = drive.pcbs.get().pcb.current
    assert person.get(f"/pcb-revisions/{revision.pk}/health") == found


def test_health_says_where_a_line_without_a_number_is(ada) -> None:
    bom = "KPN,Quantity,Designator,Description\n,2,R1 R2,Pull-up\n,1,U7,\n"
    board = world.new_board(ada, "Control", "A", bom)
    lines = Api(ada).get(f"/pcb-revisions/{board.pk}/health")["lines"]
    places = [(place["pcb"], place["references"]) for line in lines for place in line["places"]]
    assert sorted(places) == [("Control", "R1, R2"), ("Control", "U7")]


def test_sustaining(ada, ben, make_user, drive, part) -> None:
    person = Api(ada)
    (row,) = person.get("/sustaining/parts-without-mpn")["items"]
    assert row["kpn"] == part.kpn and [one["name"] for one in row["needed_by"]] == ["Drive"]
    item = world.approved_mpn(ada, ben, status="nrnd")
    world.use_mpn(ada, ben, part, item)
    assert person.get("/sustaining/parts-without-mpn")["total"] == 0
    (row,) = person.get("/sustaining/parts-at-risk")["items"]
    assert (row["kpn"], row["active"], row["ending"], row["used"]) == (part.kpn, 0, 1, True)
    librarian = Api(make_user("librarian", "part.view"))
    (row,) = librarian.get("/sustaining/parts-at-risk")["items"]
    assert row["used"] is None and row["needed_by"] == []
    librarian.get("/sustaining/parts-without-mpn", expect=403)
    assert person.get("/sustaining/checks-due") == {"mpns": 0}
