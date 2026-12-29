"""What AI clients can find out about symbols, footprints, PCB revisions and distributors."""

from dataclasses import replace

import pytest

from partstudio.core.errors import Unavailable
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import Part
from partstudio.domain.pricing.distributors import configure
from partstudio.domain.pricing.models import Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found
from partstudio.interfaces.mcp.registry import call
from partstudio.platform.reviews.steps import submit
from tests import world
from tests.oauth_client import HERE

OFFER = Found("WM-1", "https://example.com/p", 5000, "EUR", [(1, "0.09"), (100, "0.012")])


@pytest.fixture
def header(ada, ben, drives) -> Part:
    """An approved part with approved CAD data."""
    found = Part.objects.get(kpn="1301-001")
    world.cad_for(ada, ben, found)
    return found


# --- Finding something -----------------------------------------------------


def test_one_search_for_every_name(ada, header, signed_in) -> None:
    everything = signed_in(ada)

    def areas(client, text: str) -> dict[str, list[str]]:
        found = client.use("search_everything", query=text)["areas"]
        return {one["area"]: [row["name"] for row in one["rows"]] for one in found}

    assert areas(everything, "r_0603") == {"library": ["R_0603"]}
    by_mpn = {"parts": ["1301-001"], "mpns": ["43045-0400"]}
    assert areas(everything, "430450400") == by_mpn
    assert areas(everything, "control") == {"pcbs": ["Control"]}
    assert areas(signed_in(ada, ["part.view"]), "control") == {}
    (parts,) = everything.use("search_everything", query="1301-001")["areas"]
    row = {"name": "1301-001", "about": "Header 4 pins", "exact": True}
    assert parts["rows"] == [{**row, "page": f"{HERE}/parts/1301-001"}]


def test_parts_by_their_state(ada, header, signed_in) -> None:
    ai = signed_in(ada)

    def found(**arguments: object) -> list[str]:
        return [row["kpn"] for row in ai.use("search_parts", **arguments)["rows"]]

    assert found(status="approved") == found(in_kicad=True) == ["1301-001"]
    assert found(status="draft") == found(in_kicad=False) == ["1102-001"]
    assert found(status="draft", in_kicad=True) == []


def test_mpns_by_their_state(ada, header, signed_in) -> None:
    ai = signed_in(ada)
    world.new_mpn(ada, "NEW-1")

    def found(**arguments: object) -> list[str]:
        return [row["mpn"] for row in ai.use("search_mpns", **arguments)["rows"]]

    assert found(approval="draft") == ["NEW-1"] and found(approval="approved") == ["43045-0400"]
    assert found(check_due=True) == ["43045-0400", "NEW-1"]
    ManufacturerPart.objects.filter(mpn="NEW-1").update(status="obsolete")  # nothing to check
    assert found(check_due=True) == ["43045-0400"]


# --- The library -----------------------------------------------------------


def test_searching_the_library(ada, header, signed_in) -> None:
    ai = signed_in(ada)
    found = ai.use("search_library", query="0603")
    (row,) = found["rows"]
    assert found["total"] == 1 and (row["kind"], row["name"]) == ("footprint", "R_0603")
    assert (row["pads"], row["courtyard_mm"], row["used_by_parts"]) == (2, [2.96, 1.46], 1)
    assert row["model_3d"] == "R_0603.step" and row["state"] == "Approved"
    (symbol,) = ai.use("search_library", kind="symbol")["rows"]
    assert (symbol["name"], symbol["pins"], symbol["reference"]) == ("R", 2, "R")
    assert ai.use("search_library", unused=True)["rows"] == []
    assert "kind: Input should be 'symbol'" in ai.refused("search_library", kind="model")


def test_a_symbol_with_its_pins(ada, header, signed_in) -> None:
    ai = signed_in(ada)
    symbol = ai.use("get_library_item", kind="symbol", name="r", limit=1)
    pin = {"number": "1", "name": "", "type": "passive", "unit": 1}
    assert (symbol["total"], symbol["rows"], symbol["next_offset"]) == (2, [pin], 1)
    assert symbol["parts"] == ["1301-001"] and symbol["newer_version"] is None
    assert {"rule", "text", "must", "pins_or_pads"} == set(symbol["convention"][0])
    assert "Call search_library" in ai.refused("get_library_item", kind="footprint", name="R")


def test_a_footprint_with_a_newer_version(ada, header, signed_in) -> None:
    draft = world.next_footprint(ada)
    submit(ada, draft, draft.version)
    footprint = signed_in(ada).use("get_library_item", kind="footprint", name="R_0603")
    first, second = footprint["rows"]
    assert (first["number"], first["type"], first["hole"]) == ("1", "smd", None)
    assert first["x"] == -second["x"] and first["y"] == second["y"] == 0  # to compare in mm
    assert first["width"] > 0 and first["height"] > 0 and footprint["version"] == 1
    newer = footprint["newer_version"]
    assert (newer["version"], newer["state"], newer["change"]) == (2, "In review", "Better")
    assert newer["differences"]


def test_a_long_library_needs_no_more_queries(ada, header, django_assert_max_num_queries) -> None:
    for number in range(8):
        files = [f for f in world.cad_files(f"R{number}", f"R_{number}") if "step" not in f.name]
        world.new_cad(ada, world.new_part(ada, header.category, f"Part {number}"), files)
    with django_assert_max_num_queries(6):
        assert call(ada, "search_library", {})["total"] == 18
    with django_assert_max_num_queries(12):
        assert call(ada, "get_library_item", {"kind": "symbol", "name": "R"})["total"] == 2


# --- PCB revisions and BOMs ------------------------------------------------


def test_a_pcb_revision(ada, header, signed_in) -> None:
    ai = signed_in(ada)
    found = ai.use("get_pcb_revision", pcb="control", revision="a")
    assert (found["pcb"], found["revision"], found["state"]) == ("Control", "A", "Draft")
    assert (found["bom_file"], found["bom_lines"]) == ("bom.csv", 4)
    problems = {"No part number": 1, "Unknown number": 1, "Not approved": 1}
    assert found["bom_problems"] == problems
    assert found["released"] is None and "edit_version" not in found


def test_a_bom_is_checked_without_saving_it(ada, header, signed_in) -> None:
    ai = signed_in(ada)
    text = "Reference;KPN;Qty;DNP\nX1 X2;1301-001;2;\nR1;1102-001;1;\nU1;;1;\nR9;1102-001;1;x\n"
    found = ai.use("check_bom_file", bom_csv=text)
    assert (found["lines"], found["lines_not_fitted"], found["total"]) == (3, 1, 2)
    assert found["problems"] == {"No part number": 1, "Not approved": 1}
    assert [row["problem"] for row in found["rows"]] == ["Not approved", "No part number"]
    every = ai.use("check_bom_file", bom_csv=text, only_problems=False)["rows"]
    assert [row["references"] for row in every] == ["X1, X2", "R1", "U1"]
    assert [mpn["mpn"] for mpn in every[0]["mpns"]] == ["43045-0400"]
    assert ai.use("list_pcbs")["total"] == 1  # only the one of the drives

    wrong = "KPN,Qty\n1301-001,many\n1102-001,-1\n"
    refused = ai.refused("check_bom_file", bom_csv=wrong)
    assert "Row 2" in refused and "Row 3" in refused  # all of them at once
    assert "No heading" in ai.refused("check_bom_file", bom_csv="Hello")


def test_mpns_in_a_bom_need_their_own_privilege(ada, header, signed_in) -> None:
    (row, *_) = signed_in(ada).use("get_bom", pcb="Control")["rows"]
    assert row["mpns"][0]["mpn"] == "43045-0400"
    (row, *_) = signed_in(ada, ["product.view"]).use("get_bom", pcb="Control")["rows"]
    assert row["kpn"] == "1301-001" and "mpns" not in row


# --- Distributors ----------------------------------------------------------


def test_asking_distributors(ada, boss, header, with_prices, signed_in, monkeypatch) -> None:
    ai, asked = signed_in(ada, with_prices), []
    wanted = {"manufacturer": "molex", "mpn": "430450400"}
    assert "No distributor is connected" in ai.refused("fetch_distributor_prices", **wanted)

    def answer(one, _) -> list[Found]:
        asked.append(one.mpn)
        return [OFFER]

    def full(*_) -> None:
        raise Unavailable("Daily limit reached.")

    for code, ask in (("digikey", answer), ("mouser", full)):
        monkeypatch.setitem(CONNECTIONS, code, replace(CONNECTIONS[code], ask=ask, keys=()))
        provider = Provider.objects.get(code=code)
        configure(boss, provider, enabled=True, cache_hours=24, quota=None)
    for again in (False, False, True):
        found = ai.use("fetch_distributor_prices", **wanted, again=again)
        assert found["asked"] == ["DigiKey"]
        assert found["without_answer"] == {"Mouser": "Daily limit reached."}
        (price,) = found["distributor_prices"]
        assert (price["stock"], price["price_from_quantity"]["100"]) == (5000, "0.012")
    assert asked == ["43045-0400"] * 2  # the second time, the prices were still known

    world.new_mpn(ada, "XFMR-1", custom_made=True)
    special = {"manufacturer": "Vishay", "mpn": "XFMR-1"}
    assert "made to our specification" in ai.refused("fetch_distributor_prices", **special)
    assert "Call search_mpns" in ai.refused("fetch_distributor_prices", manufacturer="x", mpn="y")
