"""Categories, parts and the MPNs they may use."""

from uuid import UUID

import pytest

from partstudio.domain.parts.models import MpnUse, Part, PartRevision
from partstudio.domain.products.products import ProductDetails, add_part, add_pcb, create_product
from partstudio.platform.reviews.models import Entry
from partstudio.platform.reviews.steps import discard, restore
from tests import world
from tests.interfaces.api.client import Api


@pytest.fixture
def resistance(boss, resistors) -> str:
    """The ID of a required parameter."""
    data = {"name": "Resistance", "kind": "number", "unit": "Ω", "required": True}
    return Api(boss).post(f"/categories/{resistors.code}/parameters", data)["parameters"][0]["id"]


# --- Categories ------------------------------------------------------------


def test_a_category_with_parameters(ada, boss) -> None:
    person = Api(boss)
    made = person.post("/categories", {"code": "1201", "name": "Capacitors"})
    assert made["parameters"] == [] and made["parts"] == 0
    changed = person.put("/categories/1201", {"name": "Ceramic capacitors", "active": False})
    assert changed["active"] is False
    with_choice = person.post(
        "/categories/1201/parameters",
        {"name": "Dielectric", "kind": "choice", "choices": ["C0G", "X7R"], "position": 5},
    )
    (dielectric,) = with_choice["parameters"]
    assert dielectric["choices"] == ["C0G", "X7R"] and dielectric["has_values"] is False
    renamed = person.put(
        f"/parameters/{dielectric['id']}",
        {"name": "Class", "kind": "choice", "choices": ["C0G", "X7R", "X5R"]},
    )
    assert renamed["parameters"][0]["name"] == "Class"
    person.delete(f"/parameters/{dielectric['id']}")
    assert person.get("/categories/1201")["parameters"] == []
    twice = person.post("/categories", {"code": "1201", "name": "Again"}, expect=422)
    assert list(twice["fields"]) == ["code"]


def test_categories_come_in_the_order_of_their_codes(boss, part) -> None:
    person = Api(boss)
    for code in ("2101", "1001"):
        person.post("/categories", {"code": code, "name": f"Name of {code}"})
    assert [one["code"] for one in person.get("/categories")] == ["1001", "1102", "2101"]


def test_only_administrators_maintain_categories(ada, resistors, resistance) -> None:
    person = Api(ada)
    (listed,) = person.get("/categories")  # everybody needs them for filters and forms
    assert [one["name"] for one in listed["parameters"]] == ["Resistance"]
    person.get("/categories/1102", expect=403)
    person.post("/categories", {"code": "1300", "name": "Mine"}, expect=403)
    person.put("/categories/1102", {"name": "Mine"}, expect=403)
    person.post("/categories/1102/parameters", {"name": "X", "kind": "text"}, expect=403)
    person.delete(f"/parameters/{resistance}", expect=403)


# --- Organisations ---------------------------------------------------------


def test_an_organisation_with_its_numbers(ada, boss, resistors) -> None:
    person = Api(boss)
    (main,) = Api(ada).get("/organisations")
    assert (main["name"], main["pattern"], main["parts"]) == ("Main", "{category}-###", 0)
    path = f"/organisations/{main['id']}"
    reserved = {"category": "1102", "first": 1, "last": 50, "reason": "Previous library"}
    (old,) = person.post(f"{path}/ranges", reserved)["ranges"]
    assert (old["name"], old["category"], old["used"]) == ("1102-001 to 1102-050", "1102", 0)
    assert Api(ada).get(f"{path}/numbers?category=1102") == {
        "next_kpn": "1102-051",
        "open_ranges": ["1102-001 to 1102-050"],
    }
    assert person.post(f"/ranges/{old['id']}/close")["ranges"][0]["closed"] is True
    assert person.get(f"{path}/numbers?category=1102")["open_ranges"] == []
    more = person.post(f"{path}/ranges", {**reserved, "first": 60, "last": 70})
    person.delete(f"/ranges/{more['ranges'][1]['id']}")
    assert len(person.get(path)["ranges"]) == 1
    changed = person.put(path, {"name": "Munich", "pattern": "M-#####"})
    assert (changed["name"], changed["takes_existing"]) == ("Munich", False)
    assert person.get(f"{path}/numbers?category=1102")["next_kpn"] == "M-00001"
    wrong = person.put(path, {"name": "Munich", "pattern": "M"}, expect=422)
    assert list(wrong["fields"]) == ["pattern"]


def test_only_administrators_manage_organisations(ada, boss) -> None:
    berlin = Api(boss).post("/organisations", {"name": "Berlin", "takes_existing": True})
    person, path = Api(ada), f"/organisations/{berlin['id']}"
    assert [one["name"] for one in person.get("/organisations")] == ["Berlin", "Main"]
    person.get(path, expect=403)
    person.put(path, {"name": "Mine"}, expect=403)
    person.post("/organisations", {"name": "Mine"}, expect=403)
    person.post(f"{path}/ranges", {"first": 1, "last": 2, "reason": "x"}, expect=403)


def test_a_reviewer_sees_the_whole_content_of_a_new_part(ada, boss, ben, resistance) -> None:
    berlin = Api(boss).post("/organisations", {"name": "Berlin", "takes_existing": True})["id"]
    data = {"organisation": berlin, "category": "1102", "kpn": "R-10k", "description": "10k"}
    made = Api(ada).post("/parts", {**data, "values": {resistance: "10k"}, "send": {}})
    found = Api(ben).get(f"/part-revisions/{made['open_revision']['id']}")
    assert (found["compared_with"], found["number_is_final"]) == (None, False)
    assert {one["name"]: one["after"] for one in found["changes"]} == {
        "Category": "1102 Resistors",
        "Organisation": "Berlin",
        "Description": "10k",
        "Resistance": "10 kΩ",
        "Notes": "",
    }


def test_parts_of_another_organisation(ada, boss, ben, part) -> None:
    berlin = Api(boss).post("/organisations", {"name": "Berlin", "takes_existing": True})["id"]
    person, new = Api(ada), {"category": "1102", "description": "10k"}
    assert list(person.post("/parts", new, expect=422)["fields"]) == ["organisation"]
    made = person.post("/parts", {**new, "organisation": berlin, "kpn": "R0603-10K/1%"})
    assert (made["kpn"], made["organisation"]["name"]) == ("R0603-10K/1%", "Berlin")
    assert made["number_is_final"] is False
    listed = person.get(f"/parts?organisation={berlin}")
    assert [one["kpn"] for one in listed["items"]] == ["R0603-10K/1%"]
    assert person.get("/parts")["total"] == 2

    # The number is written in an address like in the link to its page.
    path = "/parts/R0603-10K~2F1~25"
    draft = person.get(f"{path}/draft")
    assert draft["can_identify"] is True
    assert person.get("/parts/1102-001/draft")["can_identify"] is False
    identity = {"organisation": berlin, "category": "1102", "kpn": "R0603-10k/1%"}
    change = {"source": draft["source"], "version": draft["version"], "description": "10k"}
    corrected = person.put(f"{path}/draft", {**change, "identity": identity, "send": {}})
    assert corrected["kpn"] == "R0603-10k/1%"
    revision = corrected["open_revision"]
    world.approve_it(ada, ben, PartRevision.objects.get(pk=revision["id"]))
    approved = person.get(path)  # capital letters do not matter
    assert (approved["kpn"], approved["number_is_final"]) == ("R0603-10k/1%", True)
    assert person.get(f"{path}/draft")["can_identify"] is False
    assert person.get(f"{path}/history")["total"] > 3
    person.get("/parts/R0603-10K", expect=404)


# --- Parts -----------------------------------------------------------------


def test_a_new_part_can_be_sent_at_once(ada, ben, resistors, resistance) -> None:
    person = Api(ada)
    missing = person.post(
        "/parts", {"category": "1102", "description": "10k", "send": {}}, expect=422
    )
    assert list(missing["fields"]) == [f"values.{resistance}"]
    assert not Part.objects.exists()  # sending failed, so nothing was created
    made = person.post(
        "/parts",
        {
            "category": "1102",
            "description": "Resistor 10k",
            "values": {resistance: "10k"},
            "send": {"to": str(ben.pk), "text": "For the new board"},
        },
    )
    assert made["kpn"] == "1102-001" and made["approved"] is False
    assert made["values"] == [{"parameter": resistance, "name": "Resistance", "value": "10 kΩ"}]
    opened = made["open_revision"]
    assert opened["state"] == "in_review" and opened["pending"][0]["name"] == "ben"
    assert made["can_edit"] is False
    assert Entry.objects.get(step="submitted").text == "For the new board"


def test_a_part_with_an_existing_number(ada, boss, resistors) -> None:
    person = Api(boss)
    reserved = {"category": "1102", "first": 1, "last": 9, "reason": "Previous library"}
    person.post(f"/organisations/{world.main().pk}/ranges", reserved)
    made = person.post("/parts", {"category": "1102", "kpn": "1102-007", "description": "Old"})
    assert made["kpn"] == "1102-007" and made["origin"] == "existing"
    data = {"category": "1102", "kpn": "1102-008", "description": "Old"}
    Api(ada).post("/parts", data, expect=403)


def test_an_approved_part_changes_in_a_new_revision(ada, part) -> None:
    person, address = Api(ada), f"/parts/{part.kpn}"
    draft = person.get(f"{address}/draft")
    assert draft["is_draft"] is False and draft["needs_reason"] is True
    change = {
        "source": draft["source"],
        "version": draft["version"],
        "description": "Resistor 0603",
        "notes": "",
    }
    refused = person.put(f"{address}/draft", change, expect=422)
    assert list(refused["fields"]) == ["reason"]
    saved = person.put(f"{address}/draft", {**change, "reason": "Size added"})
    assert saved["description"] == "Resistor" and saved["approved"] is True
    assert saved["open_revision"]["number"] == 2 and saved["can_edit"] is True
    again = person.get(f"{address}/draft")
    assert again["is_draft"] is True and again["approved_description"] == "Resistor"
    assert again["description"] == "Resistor 0603" and again["change_reason"] == "Size added"
    late = person.put(f"{address}/draft", {**change, "reason": "Other"}, expect=409)
    assert late["code"] in ("conflict", "outdated")
    rows = person.get(f"{address}/revisions")
    assert [(row["number"], row["state"], row["replaced"]) for row in rows] == [
        (2, "draft", False),
        (1, "approved", False),
    ]
    history = person.get(f"{address}/history")["items"]
    assert history[0]["reason"] == "Size added"


def test_what_a_reviewer_sees(ada, ben, part) -> None:
    item = world.approved_mpn(ada, ben)
    world.use_mpn(ada, ben, part, item)
    revision = world.change(ada, part, description="Resistor 0603")
    found = Api(ben).get(f"/part-revisions/{revision.pk}")
    assert found["compared_with"] == 1 and found["change_reason"] == "Better"
    changed = [one for one in found["changes"] if one["changed"]]
    assert [(one["before"], one["after"]) for one in changed] == [("Resistor", "Resistor 0603")]
    assert [one["mpn"]["mpn"] for one in found["mpns_in_use"]] == ["CRCW0603"]
    assert found["new_mpns"] == []


def test_do_not_use(ada, ben, resistors, part) -> None:
    other = world.approved_part(ada, ben, resistors, "Better resistor")
    person = Api(ada)
    refused = person.post(f"/parts/{part.kpn}/do-not-use", {"replaced_by": "x"}, expect=422)
    assert set(refused["fields"]) <= {"reason", "replaced_by"}
    found = person.post(
        f"/parts/{part.kpn}/do-not-use", {"reason": "Too noisy", "replaced_by": other.kpn}
    )
    assert found["do_not_use"] is True and found["replaced_by"] == other.kpn
    assert person.get(f"/parts/{other.kpn}")["replaces"] == [part.kpn]
    (row,) = person.get("/parts", status="do_not_use")["items"]
    assert row["replaced_by"] == other.kpn
    assert person.get("/parts", usable="true")["total"] == 1
    found = person.post(f"/parts/{part.kpn}/use-again", {"reason": "Fixed"})
    assert found["do_not_use"] is False


def test_the_list_filters_by_parameters(ada, resistors, resistance) -> None:
    for text in ("1k", "4k7", "47k"):
        world.new_part(ada, resistors, f"Resistor {text}", {UUID(resistance): text})
    person = Api(ada)

    def found(**query: object) -> list[str]:
        items = person.get("/parts", category="1102", **query)["items"]
        return [item["description"].removeprefix("Resistor ") for item in items]

    assert found(value=f"{resistance}:1k..10k") == ["1k", "4k7"]
    assert found(value=f"{resistance}:>2k", sort=f"-{resistance}") == ["47k", "4k7"]
    assert found(q="47k", status="draft") == ["47k"]
    row = person.get("/parts", q="47k")["items"][0]
    assert row["values"] == {resistance: "47 kΩ"} and row["open_state"] == "draft"
    for query in (
        {"value": f"{resistance}:1k"},  # of which category?
        {"category": "1102", "value": "resistance:1k"},
        {"category": "1102", "value": [f"{resistance}:>1k", f"{resistance}:<1M"]},
    ):
        assert list(person.get("/parts", **query, expect=422)["fields"]) == ["value"]
    wrong = person.get("/parts", category="1102", value=f"{resistance}:much", expect=422)
    assert list(wrong["fields"]) == [f"values.{resistance}"]
    person.get("/parts", category="9999", expect=404)


def test_a_discarded_part_leaves_the_lists(ada, resistors) -> None:
    person, gone = Api(ada), world.new_part(ada, resistors, "By mistake")
    assert person.get("/categories")[0]["parts"] == person.get("/organisations")[0]["parts"] == 1
    discard(ada, gone.shown, 1, text="It exists already")
    assert person.get("/parts")["total"] == 0
    assert person.get("/categories")[0]["parts"] == person.get("/organisations")[0]["parts"] == 0
    (row,) = person.get("/parts", status="discarded")["items"]
    assert row["discarded"] and not row["approved"] and row["open_state"] is None
    found = person.get(f"/parts/{gone.kpn}")
    assert found["discarded"] and not found["can_propose"] and found["can_edit"]
    assert (found["decided_by"]["name"], found["decision_note"]) == (
        str(ada),
        "It exists already",
    )


def test_where_a_part_is_used(ada, ben, part) -> None:
    revision = world.released_board(ada, ben, "Control", "A", {part.kpn: 4})
    product = create_product(ada, ProductDetails("Drive"))
    add_pcb(ada, product, revision.pcb, quantity=2)
    add_part(ada, product, part.kpn, quantity=1)
    old = world.released_board(ada, ben, "Old", "A", {part.kpn: 9})
    world.released_board(ada, ben, old.pcb, "B", {"1102-404": 1})
    found = Api(ada).get(f"/parts/{part.kpn}/usage")
    assert (found["replaced"], found["discontinued"]) == (1, 0)
    (board,) = found["on_pcbs"]
    assert (board["pcb"]["name"], board["revision"]["name"], board["quantity"]) == (
        "Control",
        "A",
        "4",
    )
    assert [one["name"] for one in board["products"]] == ["Drive"]
    assert [one["quantity"] for one in found["directly"]] == ["1"]
    found = Api(ada).get(f"/parts/{part.kpn}/usage", replaced="true")
    assert [(one["pcb"]["name"], one["replaced"]) for one in found["on_pcbs"]] == [
        ("Control", False),
        ("Old", True),
    ]


# --- MPNs of a part --------------------------------------------------------


def test_an_mpn_is_proposed_and_approved(ada, ben, part) -> None:
    item, person = world.approved_mpn(ada, ben), Api(ada)
    suggested = person.get(f"/parts/{part.kpn}/mpn-suggestions", q="crcw")
    assert [one["mpn"] for one in suggested["items"]] == ["CRCW0603"]
    data = {"mpn_id": str(item.pk), "restriction": "Only 1 %", "reason": "Second source"}
    (use,) = person.post(f"/parts/{part.kpn}/mpns", data)
    assert use["state"] == "in_review" and use["restriction"] == "Only 1 %"
    assert use["removal"] == "take_back"
    assert use["review"]["link"] == f"/reviews/mpn_use/{use['id']}"
    assert Entry.objects.filter(step="submitted").latest("at").text == "Second source"

    reviewer = Api(ben)
    detail = reviewer.get(f"/mpn-uses/{use['id']}")
    assert detail["kpn"] == part.kpn and detail["others"] == []
    step = {"action": "approve", "version": use["version"]}
    assert reviewer.post_form(f"/reviews/mpn_use/{use['id']}/steps", step)["state"] == "approved"
    (use,) = reviewer.get(f"/parts/{part.kpn}/mpns")
    assert use["state"] == "approved" and use["removal"] == "revoke" and use["review"] is None
    assert person.get(f"/parts/{part.kpn}/mpns")[0]["removal"] is None
    step = {"action": "revoke", "version": use["version"], "text": "Too expensive"}
    reviewer.post_form(f"/reviews/mpn_use/{use['id']}/steps", step)
    assert reviewer.get(f"/parts/{part.kpn}/mpns") == []


def test_a_proposal_for_a_draft_is_decided_with_it(ada, ben, draft_part) -> None:
    item = world.approved_mpn(ada, ben)
    data = {"mpn_id": str(item.pk)}
    (use,) = Api(ada).post(f"/parts/{draft_part.kpn}/mpns", data)
    assert use["review"]["kind"] == "part_revision"
    world.approve_it(ada, ben, draft_part.shown)
    assert MpnUse.objects.get().state == "approved"


def test_an_mpn_that_is_not_approved_yet(ada, draft_part) -> None:
    person, address = Api(ada), f"/parts/{draft_part.kpn}"
    item = world.new_mpn(ada, "RC0603", "Yageo")
    (found,) = person.get(f"{address}/mpn-suggestions", q="rc-0603")["items"]
    assert (found["mpn"], found["state"]) == ("RC0603", "draft")
    (use,) = person.post(f"{address}/mpns", {"mpn_id": str(item.pk)})
    assert (use["mpn"]["state"], use["review"]["state"]) == ("draft", "draft")
    step = {"action": "submit", "version": 1}
    person.post_form(f"/reviews/part_revision/{draft_part.shown_id}/steps", step)
    (use,) = person.get(f"{address}/mpns")
    assert (use["mpn"]["state"], use["review"]["state"]) == ("in_review", "in_review")


def test_typing_an_mpn_that_cannot_be_added(ada, part) -> None:
    person, address = Api(ada), f"/parts/{part.kpn}"
    unknown = person.post(f"{address}/mpns", {"mpn": "RC0603"}, expect=422)
    assert unknown["fields"]["mpn"] == ["RC0603 does not exist yet. Create the MPN first."]
    assert list(person.post(f"{address}/mpns", {}, expect=422)["fields"]) == ["mpn"]
    item = discard(ada, world.new_mpn(ada, "RC0603", "Yageo"), 1, text="Typed wrong")
    found = person.get(f"{address}/mpn-suggestions", q="rc-0603")
    assert found["items"] == [] and found["known"]["manufacturer"] == "Yageo"
    assert found["known_state"] == "discarded"
    refused = person.post(f"{address}/mpns", {"mpn": "RC0603"}, expect=409)
    assert refused["detail"] == "Yageo RC0603 was discarded. Restore it first."
    restore(ada, item, item.version)
    person.post(f"{address}/mpns", {"mpn": "RC0603"})
    found = person.get(f"{address}/mpn-suggestions", q="rc-0603")
    assert found["items"] == [] and found["known_state"] == "in_review"  # it is listed already


def test_the_same_number_of_two_manufacturers(ada, ben, part) -> None:
    for maker in ("Nexperia", "Diodes"):
        world.approved_mpn(ada, ben, "BC847", maker)
    refused = Api(ada).post(f"/parts/{part.kpn}/mpns", {"mpn": "BC847"}, expect=409)
    assert "Several MPNs match" in refused["detail"]
