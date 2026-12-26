"""What the tools answer."""

from dataclasses import replace
from datetime import date

import pytest
from django.utils import timezone

from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.models import Part
from partstudio.domain.pricing.models import CachedPrice, Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.purchases import PurchaseDetails, add_purchase
from partstudio.domain.products.models import Pcb, PcbRevision, Product
from partstudio.interfaces.mcp.registry import call, tools
from partstudio.platform.reviews.steps import approve, submit
from tests import world
from tests.oauth_client import HERE


@pytest.fixture
def released(ada, ben, drives) -> PcbRevision:
    """The control board, now with a BOM that can be released."""
    world.approve_it(ada, ben, Part.objects.get(kpn="1102-001").shown)
    board = PcbRevision.objects.get()
    text = "KPN,Qty,References\n1301-001,2,X1 X2\n1102-001,5,\n"
    world.upload_bom(ada, board, board.version, "bom.csv", world.file(text))
    return world.approve_it(ada, ben, board)


# --- The parts of all products ---------------------------------------------


def test_all_connectors_in_all_products(ada, drives, signed_in) -> None:
    answer = signed_in(ada).use("parts_in_products", categories=["connector"])
    assert answer["total"] == 1
    (row,) = answer["rows"]
    assert row["kpn"] == "1301-001" and row["page"] == f"{HERE}/parts/1301-001"
    assert row["quantity_in_one"] == {"MV 10": "2", "MV 20": "4"}
    assert row["mpns"][0]["datasheet"] == "https://example.com/43045.pdf"
    assert "price" not in row and answer["prices"] == "not allowed"
    missing = answer["could_be_missing"]
    assert missing["products_without_bom"] == ["Empty"]
    assert missing["bom_lines_without_known_part_total"] == 2
    drafts = ["Control revision A in MV 10", "Control revision A in MV 20"]
    assert answer["counted_from_drafts"] == drafts
    texts = {row["description"]: row["products"] for row in missing["bom_lines_without_known_part"]}
    assert texts == {"Mystery plug": ["MV 10", "MV 20"], "Old plug": ["MV 10", "MV 20"]}


def test_prices_when_the_administrator_allows_them(ada, drives, with_prices, signed_in) -> None:
    ai = signed_in(ada, with_prices)
    # 50 of both drives need 300 connectors, so the price from 100 pieces counts.
    (row,) = ai.use("parts_in_products", categories=["1301"], units=50)["rows"]
    assert (row["price"]["price_for_one"], row["price"]["at_quantity"]) == ("1.5", "300")
    cost = ai.use("bom_cost", product="MV 10", units=1)
    assert cost["parts_for_one"] == "4.00" and cost["lines_without_price"] == 3
    problems = {line["kpn"]: line["problem"] for line in cost["rows"]}
    assert problems == {
        None: "No part number",
        "1301-999": "Unknown part number",
        "1102-001": "No price",
        "1301-001": None,
    }


def test_a_page_has_the_same_prices_as_the_whole_list(ada, drives, with_prices, signed_in) -> None:
    ai = signed_in(ada, with_prices)
    every = ai.use("parts_in_products")["rows"]
    assert len(every) == 2 and any(row["price"] for row in every)
    assert [ai.use("parts_in_products", limit=1, offset=n)["rows"][0] for n in (0, 1)] == every


def test_discontinued_products_are_left_out_and_named(ada, drives, signed_in) -> None:
    Product.objects.filter(name="MV 20").update(lifecycle="discontinued")
    ai = signed_in(ada)

    def found(**arguments: object) -> tuple[list[str], list[str]]:
        answer = ai.use("parts_in_products", categories=["1301"], **arguments)
        return list(answer["rows"][0]["quantity_in_one"]), answer["discontinued_left_out"]

    assert found() == (["MV 10"], ["MV 20"])
    assert found(include_discontinued=True) == (["MV 10", "MV 20"], [])
    assert found(products=["mv 20"]) == (["MV 20"], [])  # asked for by name


# --- All tools -------------------------------------------------------------


def test_every_tool_that_reads_answers(ada, drives, with_prices, signed_in) -> None:
    ai = signed_in(ada)
    answers = {
        "list_categories": ai.use("list_categories"),
        "search_parts": ai.use("search_parts", query="header", category="1301"),
        "get_part": ai.use("get_part", kpn="1301-001"),
        "search_mpns": ai.use("search_mpns", query="molex"),
        "parts_at_risk": ai.use("parts_at_risk"),
        "parts_in_products": ai.use("parts_in_products"),
        "list_products": ai.use("list_products", query="drives", limit=2),
        "list_pcbs": ai.use("list_pcbs", query="control"),
        "get_bom": ai.use("get_bom", product="mv 20"),
        "where_is_used": ai.use("where_is_used", kpn="1301-001"),
        "check_bom_health": ai.use("check_bom_health", pcb="Control"),
        "my_reviews": ai.use("my_reviews"),
        "bom_cost": signed_in(ada, with_prices).use("bom_cost", pcb="Control"),
        "search_everything": ai.use("search_everything", query="control"),
        "get_pcb_revision": ai.use("get_pcb_revision", pcb="control"),
    }
    on_their_own = {"compare_pcb_revisions", "check_bom_file", "fetch_distributor_prices"}
    of_the_library = {"search_library", "get_library_item"}
    reading = {name for name, tool in tools.items() if not tool.effect.writes}
    assert set(answers) | on_their_own | of_the_library == reading
    assert [row["parts"] for row in answers["list_categories"]["rows"]] == [1, 1]
    assert answers["search_parts"]["rows"][0]["approved"] is True
    assert answers["get_part"]["mpns"][0]["approval_for_this_part"] == "Approved"
    assert answers["list_products"]["next_offset"] == 2
    found = answers["search_mpns"]["rows"][0]
    assert found["approved_for_parts"] == ["1301-001"] and "distributor_prices" not in found
    assert found["offers"] == "This connection may not see prices."
    assert answers["list_pcbs"]["rows"][0]["in_products"] == {"MV 10": 1, "MV 20": 2}
    assert answers["where_is_used"]["rows"][0]["products"] == {"MV 10": "2", "MV 20": "4"}
    assert answers["check_bom_health"]["total"] > 0
    other = {"kpn": "1102-001", "description": "=Resistor", "quantity": "1"}
    assert answers["get_bom"]["other_parts"] == [other]
    used = ai.use("where_is_used", kpn="1102-001")
    assert used["directly_in_products"] == {"MV 20": "1"} and used["discontinued"] == []
    assert ai.use("get_bom", pcb="control", revision="a")["total"] == 4


def test_a_long_list_needs_no_more_queries(ada, ben, drives, django_assert_max_num_queries) -> None:
    for number in range(12):
        world.new_mpn(ada, f"MANY{number}00")
    with django_assert_max_num_queries(12):
        assert call(ada, "search_mpns", {"query": "many"})["total"] == 12
    with django_assert_max_num_queries(25):
        assert call(ada, "parts_in_products", {})["total"] == 2
    with django_assert_max_num_queries(25):
        call(ada, "parts_at_risk", {})


def test_searching_mpns(ada, drives, signed_in) -> None:
    ai = signed_in(ada)
    world.new_mpn(ada, "ZZ-0603", description="Coil", custom_made=True, rohs="not_compliant")
    ManufacturerPart.objects.filter(mpn="ZZ-0603").update(status="obsolete")

    def found(**arguments: object) -> list[str]:
        return [row["mpn"] for row in ai.use("search_mpns", **arguments)["rows"]]

    assert found() == ["43045-0400", "ZZ-0603"]
    for wanted in ("0603", "vishay", "coil"):
        assert found(query=wanted) == ["ZZ-0603"]
    assert found(status="obsolete") == found(rohs="not_compliant") == ["ZZ-0603"]
    assert found(custom_made=True) == ["ZZ-0603"] and found(custom_made=False) == ["43045-0400"]


def test_an_mpn_has_its_offers_and_kept_distributor_prices(
    ada, drives, with_prices, signed_in, monkeypatch
) -> None:
    monkeypatch.setitem(CONNECTIONS, "digikey", replace(CONNECTIONS["digikey"], keys=()))
    Provider.objects.filter(code="digikey").update(enabled=True, cache_hours=24)
    offer = {"sku": "WM-1", "url": "", "stock": 5, "currency": "USD", "breaks": [[1, "2.10"]]}
    CachedPrice.objects.create(
        provider_id="digikey",
        manufacturer_part=ManufacturerPart.objects.get(),
        offers=[offer],
        fetched_at=timezone.now(),
    )
    ai = signed_in(ada, with_prices)
    (row,) = ai.use("search_mpns", query="43045")["rows"]
    assert row["offers"][0]["price_from_quantity"] == {"1": "2", "100": "1.5"}
    assert row["distributor_prices"][0]["price_from_quantity"] == {"1": "2.10"}
    (part,) = ai.use("get_part", kpn="1301-001")["mpns"]
    assert part["offers"] == row["offers"]
    assert part["distributor_prices"] == row["distributor_prices"]


# --- Risks -----------------------------------------------------------------


def test_parts_at_risk_name_their_products(ada, drives, signed_in) -> None:
    ai = signed_in(ada)
    assert ai.use("parts_at_risk")["total"] == 0
    ManufacturerPart.objects.update(status="last_buy", last_buy_date=date(2030, 1, 31))
    Product.objects.filter(name="MV 20").update(lifecycle="discontinued")
    (row,) = ai.use("parts_at_risk")["rows"]
    assert (row["kpn"], row["active_mpns_left"]) == ("1301-001", 0)
    assert row["mpns"][0]["being_discontinued"] is True
    assert row["mpns"][0]["last_buy_date"] == "2030-01-31"
    assert row["products"] == {"MV 10": "2"} and row["discontinued_products"] == ["MV 20"]


def test_parts_without_an_approved_mpn_are_at_risk(ada, ben, drives, signed_in) -> None:
    ai, resistor = signed_in(ada), Part.objects.get(kpn="1102-001")
    propose_mpn(ada, resistor, world.approved_mpn(ada, ben, "NEW-1"))
    found = ai.use("parts_at_risk")
    assert found["total"] == 0 and found["parts_without_approved_mpn_total"] == 1
    (row,) = found["parts_without_approved_mpn"]
    assert row["kpn"] == "1102-001" and row["products"] == {"MV 10": "5", "MV 20": "11"}
    assert row["mpns_waiting_for_approval"] == ["Vishay NEW-1"]
    assert found["bom_lines_without_known_part_total"] == 2

    (listed,) = ai.use("parts_in_products", categories=["1102"])["rows"]
    assert listed["mpns_waiting_for_approval"] == ["Vishay NEW-1"]
    (use,) = ai.use("get_part", kpn="1102-001")["mpns"]
    assert use["mpn_approval"] == "Approved" and use["approval_for_this_part"] == "In review"
    assert use["decided_with_revision"] == 1
    (mpn,) = ai.use("search_mpns", query="NEW-1")["rows"]
    assert (mpn["approved_for_parts"], mpn["waiting_for_parts"]) == ([], ["1102-001"])

    Product.objects.update(lifecycle="discontinued")  # nothing has to be bought any more
    assert ai.use("parts_at_risk")["parts_without_approved_mpn"] == []


# --- BOMs ------------------------------------------------------------------


def test_bom_lines_without_a_description_show_the_part(ada, drives, signed_in) -> None:
    rows = signed_in(ada).use("get_bom", pcb="Control")["rows"]
    texts = {row["kpn"]: row["description"] for row in rows}
    assert texts["1301-001"] == "Header 4 pins"
    assert texts["1301-999"] == "Old plug" and texts[None] == "Mystery plug"


def test_comparing_pcb_revisions(ada, released, signed_in) -> None:
    ai = signed_in(ada)
    assert "no release before" in ai.refused("compare_pcb_revisions", pcb="control")
    bom = "KPN,Qty,References\n1301-001,3,X1 X2 X3\n1102-009,1,R1\n"
    world.new_board(ada, Pcb.objects.get(), "B", bom)
    answer = ai.use("compare_pcb_revisions", pcb="Control", revision="b", compare_with="a")
    assert (answer["from_revision"], answer["to_revision"]) == ("A", "B")
    changes = {row["kpn"]: row for row in answer["rows"]}
    assert changes["1102-009"]["change"] == "added"
    assert changes["1102-001"]["change"] == "deleted"
    changed = changes["1301-001"]
    assert (changed["quantity_before"], changed["quantity_after"]) == ("2", "3")
    assert changed["references_added"] == ["X3"] and changed["references_removed"] == []
    same = ai.refused("compare_pcb_revisions", pcb="Control", compare_with="A")
    assert "two different" in same
    assert "Control has: B, A" in ai.refused("get_bom", pcb="Control", revision="C")


def test_what_was_last_paid(ada, ben, released, with_prices, signed_in) -> None:
    for price, day in (("41.5", date(2026, 1, 5)), ("39", date(2026, 6, 5))):
        details = PurchaseDetails("EMS One", 50, price, "EUR", ordered_on=day)
        add_purchase(ada, released, details)
    newer = world.released_board(ada, ben, released.pcb, "B", {"1301-001": 1})
    ai = signed_in(ada, with_prices)
    paid = ai.use("bom_cost", product="MV 20")["last_paid"]
    assert [(row["revision"], row["price_for_one_board"]) for row in paid] == [("A", "39")]
    assert ai.use("bom_cost", pcb="Control", revision=newer.name)["last_paid"] == []


# --- Reviews ---------------------------------------------------------------


def test_reviews_show_only_what_the_connection_may_see(ada, ben, drives, signed_in) -> None:
    item = world.new_mpn(ada, "NEW-1")
    submit(ada, item, item.version)
    world.approve_it(ada, ben, Part.objects.get(kpn="1102-001").shown)
    board = PcbRevision.objects.get()
    text = "KPN,Qty\n1301-001,2\n1102-001,5\n"
    board = world.upload_bom(ada, board, board.version, "bom.csv", world.file(text))
    submit(ada, board, board.version)

    both = signed_in(ben).use("my_reviews")["waiting_for_me"]
    assert [row["what"] for row in both] == ["Vishay NEW-1", "Control revision A"]
    assert both[1]["bom_problems"] == {"No approved MPN": 1}
    parts_only = signed_in(ben, ["part.view"]).use("my_reviews")["waiting_for_me"]
    assert [row["what"] for row in parts_only] == ["Vishay NEW-1"]
    assert parts_only[0]["review"] == f"{HERE}/reviews/mpn/{item.pk}"
    own = signed_in(ada).use("my_reviews")
    assert own["waiting_for_me"] == [] and "Vishay NEW-1" in str(own["my_open_work"])


def test_a_review_says_what_it_changes(ada, ben, drives, signed_in) -> None:
    part = Part.objects.get(kpn="1301-001")
    revision = world.change(ada, part, "Longer pins", description="Header 6 pins")
    propose_mpn(ada, part, world.approved_mpn(ada, ben, "NEW-1"))
    submit(ada, revision, revision.version)
    (row,) = signed_in(ben).use("my_reviews")["waiting_for_me"]
    change = {"what": "Description", "before": "Header 4 pins", "after": "Header 6 pins"}
    assert row["changes"] == [change] and row["reason"] == "Longer pins"
    assert row["mpns_already_in_use"] == ["Molex 43045-0400"]
    assert [new["mpn"] for new in row["new_mpns"]] == ["Vishay NEW-1"]


def test_cad_data(ada, ben, drives, signed_in) -> None:
    part = Part.objects.get(kpn="1301-001")
    draft = world.new_cad(ada, part)
    submit(ada, draft, draft.version)
    (row,) = signed_in(ben).use("my_reviews")["waiting_for_me"]
    assert row["what"] == "CAD data of 1301-001"
    assert (row["symbol_of_the_part"], row["footprint_of_the_part"]) == ("R", "R_0603")
    new = {"new_in_the_library": True, "differences": []}
    assert row["changes"] == [{"what": "Symbol R", **new}, {"what": "Footprint R_0603", **new}]
    known = signed_in(ada).use("get_part", kpn="1301-001")["cad_data"]
    assert known["approved"] is None and known["in_kicad"] is None
    assert (known["open_change"]["state"], known["open_change"]["symbol"]) == ("In review", "R")
    draft.refresh_from_db()
    approve(ben, draft, draft.version)
    known = signed_in(ada).use("get_part", kpn="1301-001")["cad_data"]
    assert (known["approved"]["symbol"], known["approved"]["footprint"]) == ("R", "R_0603")
    assert known["open_change"] is None and "edit_version" not in known
    kicad = known["in_kicad"]
    assert (kicad["symbol"], kicad["footprint"]) == ("PCM_PartStudio:R", "PCM_PartStudio:R_0603")
    assert kicad["datasheet"] == f"{HERE}/parts/1301-001"


def test_reviews_need_a_view_privilege(ada, with_prices, signed_in) -> None:
    ai = signed_in(ada, ["cost.view"])
    assert ai.ask("tools/list").json()["result"]["tools"] == []
    assert "“View parts” or" in ai.refused("my_reviews")
