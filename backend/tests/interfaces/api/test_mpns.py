"""MPNs and manufacturers."""

import pytest

from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerPart
from tests import world
from tests.interfaces.api.client import Api

ACTIVE = {"status": "active", "source": "Website"}


def test_a_new_manufacturer_has_to_be_confirmed(ada, ben) -> None:
    person = Api(ada)
    world.new_mpn(ada)  # of Vishay
    data = {"manufacturer": "Vishay Dale", "mpn": "CRCW0805", "check": ACTIVE, "send": {}}
    unsure = person.post("/mpns", data, expect=409)
    assert unsure["code"] == "needs_confirmation" and unsure["doubts"]
    assert [one["name"] for one in unsure["similar"]] == ["Vishay"]
    assert ManufacturerPart.objects.count() == 1
    made = person.post("/mpns", {**data, "confirmed": True})
    assert made["manufacturer"] == "Vishay Dale" and made["state"] == "in_review"
    assert made["status"] == "active" and made["last_check"]["source"] == "Website"
    assert made["last_check"]["by"]["name"] == "ada" and made["check_due"] is False


def test_nothing_is_stored_if_one_step_fails(ada) -> None:
    data = {
        "manufacturer": "Vishay",
        "mpn": "CRCW0603",
        "confirmed": True,
        "check": {"status": "active"},
    }
    refused = Api(ada).post("/mpns", data, expect=422)
    assert list(refused["fields"]) == ["source"]
    assert not ManufacturerPart.objects.exists() and not Manufacturer.objects.exists()


def test_a_new_mpn_can_be_proposed_for_a_part_in_one_step(ada, draft_part) -> None:
    person = Api(ada)
    data = {"manufacturer": "Vishay", "mpn": "CRCW0603", "for_part": "1102-404"}
    person.post("/mpns", {**data, "confirmed": True}, expect=404)
    assert not ManufacturerPart.objects.exists()
    data |= {"for_part": draft_part.kpn, "restriction": "Only 1 %"}
    assert person.post("/mpns", data, expect=409)["code"] == "needs_confirmation"
    made = person.post("/mpns", {**data, "confirmed": True})
    assert made["state"] == "draft"  # it is sent with the part
    (use,) = made["parts"]
    assert (use["kpn"], use["restriction"]) == (draft_part.kpn, "Only 1 %")
    assert (use["review"]["kind"], use["review"]["state"]) == ("part_revision", "draft")


def test_changing_details_and_status(ada, ben, part) -> None:
    item = world.approved_mpn(ada, ben)
    world.use_mpn(ada, ben, part, item)
    person, address = Api(ada), f"/mpns/{item.pk}"
    found = person.get(address)
    assert found["can_edit"] is True and found["parts"][0]["kpn"] == part.kpn
    change = {
        "version": found["version"],
        "manufacturer": "Vishay",
        "mpn": "CRCW0603",
        "description": "Thick film resistor",
    }
    refused = person.put(address, change, expect=422)
    assert list(refused["fields"]) == ["reason"]
    changed = person.put(address, {**change, "reason": "Added"})
    assert changed["description"] == "Thick film resistor" and changed["state"] == "approved"
    person.put(address, {**change, "reason": "Late"}, expect=409)

    last_buy = {"status": "last_buy", "source": "PCN 12"}
    refused = person.post(f"{address}/status-checks", last_buy, expect=422)
    assert list(refused["fields"]) == ["last_buy_date"]
    checked = person.post(f"{address}/status-checks", {**last_buy, "last_buy_date": "2030-06-30"})
    assert checked["status"] == "last_buy" and checked["last_buy_date"] == "2030-06-30"
    history = person.get(f"{address}/history")
    assert history["items"][0]["reason"] and history["total"] >= 4


def test_the_list_and_its_filters(ada, ben, part) -> None:
    used = world.approved_mpn(ada, ben, status="active", rohs="compliant")
    world.use_mpn(ada, ben, part, used)
    world.new_mpn(ada, "HS-1", "Fischer", custom_made=True)
    person = Api(ada)

    def found(**query: object) -> list[str]:
        return [one["mpn"] for one in person.get("/mpns", **query)["items"]]

    assert set(found()) == {"CRCW0603", "HS-1"}
    assert found(state="open") == found(custom_made="true") == found(q="fischer") == ["HS-1"]
    assert found(state="approved") == found(status="active") == found(rohs="compliant")
    assert found(custom_made="false") == found(state="approved") == ["CRCW0603"]
    row = person.get("/mpns", state="approved")["items"][0]
    assert row["used_by"] == 1 and row["checked_at"] and row["check_due"] is False
    person.get("/mpns", state="old", expect=422)


def test_a_discarded_mpn_can_come_back(ada) -> None:
    item, person = world.new_mpn(ada), Api(ada)
    step = {"action": "discard", "version": item.version, "text": "Typed twice"}
    person.post_form(f"/reviews/mpn/{item.pk}/steps", step)
    found = person.get(f"/mpns/{item.pk}")
    assert found["state"] == "discarded" and found["can_restore"] is True
    assert person.get("/mpns")["total"] == 0
    assert person.get("/mpns", state="discarded")["total"] == 1
    step = {"action": "restore", "version": found["version"]}
    assert person.post_form(f"/reviews/mpn/{item.pk}/steps", step)["state"] == "draft"


# --- Manufacturers ---------------------------------------------------------


@pytest.fixture
def makers(ada) -> dict[str, str]:
    world.new_mpn(ada, "CRCW0603", "Vishay")
    world.new_mpn(ada, "SI2302", "Vishay Siliconix")
    return {maker.name: str(maker.pk) for maker in Manufacturer.objects.all()}


def test_spellings(ada, makers) -> None:
    person, address = Api(ada), f"/manufacturers/{makers['Vishay']}"
    rows = person.get("/manufacturers")["items"]
    assert [(row["name"], row["mpns"]) for row in rows] == [("Vishay", 1), ("Vishay Siliconix", 1)]
    assert [one["name"] for one in rows[0]["similar"]] == ["Vishay Siliconix"]
    added = person.put(
        address, {"name": "Vishay", "add": "Vishay Dale", "reason": "Used by DigiKey"}
    )
    names = {one["name"]: one for one in added["spellings"]}
    assert names["Vishay"]["is_name"] is True and names["Vishay Dale"]["is_name"] is False
    assert [one["name"] for one in person.get("/manufacturer-suggestions", q="dale")] == ["Vishay"]
    assert person.get("/manufacturer-suggestions", q="?") == []
    everybody = person.get("/manufacturer-suggestions")
    assert [one["name"] for one in everybody] == ["Vishay", "Vishay Siliconix"]
    assert person.get("/manufacturers", q="dale")["total"] == 1
    removed = person.put(
        address,
        {"name": "Vishay", "remove": names["Vishay Dale"]["id"], "reason": "Another company"},
    )
    assert [one["name"] for one in removed["spellings"]] == ["Vishay"]
    refused = person.put(address, {"name": "Vishay", "add": "Dale"}, expect=422)
    assert list(refused["fields"]) == ["reason"]


def test_merging(ada, ben, makers) -> None:
    address = f"/manufacturers/{makers['Vishay']}"
    data = {"other": makers["Vishay Siliconix"], "reason": "One company"}
    Api(ada).post(f"{address}/merge", data, expect=403)
    merged = Api(ben).post(f"{address}/merge", data)
    assert merged["mpns"] == 2 and len(merged["spellings"]) == 2
    Api(ben).get(f"/manufacturers/{makers['Vishay Siliconix']}", expect=404)
