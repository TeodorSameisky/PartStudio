"""Products, PCBs, BOMs and manufacturing files."""

import pytest

from partstudio.domain.products.models import BomDownload, Pcb
from tests import world
from tests.interfaces.api.client import Api
from tests.interfaces.api.test_people import picture


@pytest.fixture
def product(ada) -> dict:
    return Api(ada).post(
        "/products", {"name": "X-HV-20", "tags": ["Drives", "HV"], "description": "High voltage"}
    )


# --- Products --------------------------------------------------------------


def test_a_product_and_its_content(ada, ben, part, product) -> None:
    person, address = Api(ada), f"/products/{product['id']}"
    assert product["lifecycle"] == "development" and product["tags"] == ["Drives", "HV"]
    board = world.released_board(ada, ben, "Control", "A", {part.kpn: 2})
    assert [one["name"] for one in person.get(f"{address}/free-pcbs")] == ["Control"]
    found = person.post(f"{address}/pcbs", {"pcb_id": str(board.pcb.pk), "quantity": 2})
    (use,) = found["boards"]
    assert use["quantity"] == 2 and use["revision"]["name"] == "A"
    assert person.get(f"{address}/free-pcbs") == []

    suggested = person.get(f"{address}/part-suggestions", q="resis")
    assert suggested == [{"kpn": part.kpn, "description": "Resistor"}]
    assert person.get(f"{address}/part-suggestions") == suggested  # also before anybody types
    found = person.post(f"{address}/parts", {"kpn": part.kpn, "quantity": "0.5"})
    (direct,) = found["parts"]
    assert direct["quantity"] == "0.5" and direct["approved"] is True
    assert person.get(f"{address}/part-suggestions", q="resis") == []

    found = person.patch(f"/product-pcbs/{use['id']}", {"quantity": 3, "reason": "Two axes"})
    assert found["boards"][0]["quantity"] == 3
    wrong = person.patch(
        f"/product-pcbs/{use['id']}", {"quantity": "1.5", "reason": "Half"}, expect=422
    )
    assert list(wrong["fields"]) == ["quantity"]
    found = person.patch(f"/product-parts/{direct['id']}", {"quantity": 2, "reason": "Both"})
    assert found["parts"][0]["quantity"] == "2"
    assert list(person.post(f"/product-pcbs/{use['id']}/remove", expect=422)["fields"]) == [
        "reason"
    ]
    person.post(f"/product-pcbs/{use['id']}/remove", {"reason": "Not needed"})
    found = person.post(f"/product-parts/{direct['id']}/remove", {"reason": "Not needed"})
    assert found["boards"] == found["parts"] == []
    assert person.get(f"{address}/history")["items"][0]["reason"] == "Not needed"


def test_changing_a_product_needs_a_reason(ada, product) -> None:
    person, address = Api(ada), f"/products/{product['id']}"
    data = {"name": "X-HV-20", "lifecycle": "active", "tags": ["HV"], "version": 1}
    assert list(person.put(address, data, expect=422)["fields"]) == ["reason"]
    changed = person.put(address, {**data, "reason": "Released"})
    assert changed["lifecycle"] == "active" and changed["tags"] == ["HV"]
    assert person.put(address, {**data, "reason": "Late"}, expect=409)["code"] == "outdated"


def test_the_list_of_products(ada, viewer, product) -> None:
    person = Api(ada)
    old = person.post("/products", {"name": "Old", "lifecycle": "discontinued", "tags": ["HV"]})
    names = lambda **query: [one["name"] for one in person.get("/products", **query)["items"]]  # noqa: E731
    assert names() == ["Old", "X-HV-20"]
    assert names(lifecycle="current") == names(tag=["HV", "Drives"]) == ["X-HV-20"]
    assert names(lifecycle="discontinued") == names(q="old") == ["Old"]
    tags = {one["name"]: one["products"] for one in person.get("/tags")}
    assert tags == {"Drives": 1, "HV": 2}
    assert Api(viewer).get(f"/products/{old['id']}")["can_edit"] is False
    Api(viewer).post("/products", {"name": "Mine"}, expect=403)


def test_pictures_of_products_and_pcbs(ada, viewer, product) -> None:
    person = Api(ada)
    pcb = person.post("/pcbs", {"name": "Control"})
    for address in (f"/products/{product['id']}", f"/pcbs/{pcb['id']}"):
        found = person.upload(f"{address}/picture", picture(), name="a.png", field="picture")
        assert found["picture"]
        shown = Api(viewer).get(f"{address}/picture", small="true")
        assert shown["Content-Type"] == "image/webp"
        person.delete(f"{address}/picture")
        person.get(f"{address}/picture", expect=404)


# --- PCBs ------------------------------------------------------------------


def test_from_a_new_pcb_to_its_release(ada, ben, part) -> None:
    person = Api(ada)
    pcb = person.post("/pcbs", {"name": "Control", "repository_url": "https://git.test/control"})
    revision = person.post(f"/pcbs/{pcb['id']}/revisions", {"name": "A", "notes": "First one"})
    address = f"/pcb-revisions/{revision['id']}"
    assert revision["can_edit"] is True and revision["bom_name"] is None
    text = f"KPN;Qty;Designator;DNP\n{part.kpn};2;R1,R2;\n9999-001;1;U1;\n{part.kpn};1;R3;x\n"
    revision = person.upload(f"{address}/bom", text, version=revision["version"])
    assert revision["bom_name"] == "bom.csv" and revision["not_fitted"] == 1
    late = person.upload(f"{address}/bom", text, version=1, expect=409)
    assert late["code"] == "outdated"
    broken = person.upload(f"{address}/bom", "a,b\n1,2\n", version=revision["version"], expect=422)
    assert broken["detail"] or broken["rows"]

    bom = person.get(f"{address}/bom")
    assert [(one["kpn"], one["quantity"], one["problem"]) for one in bom["lines"]] == [
        (part.kpn, "2", "no_mpn"),
        ("9999-001", "1", "unknown_number"),
    ]
    assert bom["problems"] and bom["lines"][0]["references"] == "R1, R2"
    text = text.replace("9999-001;1;U1;\n", "")
    revision = person.upload(f"{address}/bom", text, version=revision["version"])
    revision = person.upload(f"{address}/files", b"gerber", name="gerber.zip", kind="fabrication")
    (item,) = revision["files"]
    assert (item["name"], item["size"], item["kind"]) == ("gerber.zip", 6, "fabrication")
    wrong = person.upload(f"{address}/files", b"x", name="x.zip", kind="other thing", expect=422)
    assert list(wrong["fields"]) == ["kind"]
    changed = person.put(address, {"name": "A1", "notes": "First", "version": revision["version"]})
    assert changed["name"] == "A1"

    step = {"action": "submit", "version": changed["version"]}
    sent = person.post_form(f"/reviews/pcb_revision/{revision['id']}/steps", step)
    step = {"action": "approve", "version": sent["version"]}
    Api(ben).post_form(f"/reviews/pcb_revision/{revision['id']}/steps", step)
    released = person.get(address)
    assert released["state"] == "approved" and released["can_edit"] is False
    assert released["decided_by"]["name"] == "ben" and released["can_download_bom"] is True
    refused = person.upload(f"{address}/files", b"x", name="x.zip", kind="other", expect=409)
    assert refused["code"] == "conflict"
    person.delete(f"/pcb-files/{item['id']}", expect=409)
    (row,) = person.get("/pcbs", q="contr")["items"]
    assert row["released"]["name"] == "A1" and row["drafts"] == []
    assert person.get(f"/pcbs/{pcb['id']}")["revisions"][0]["replaced"] is False
    assert person.get(f"/pcbs/{pcb['id']}/history")["total"] > 3


def test_a_file_of_a_draft_can_be_removed(ada) -> None:
    person = Api(ada)
    pcb = person.post("/pcbs", {"name": "Control"})
    revision = person.post(f"/pcbs/{pcb['id']}/revisions", {"name": "A"})
    address = f"/pcb-revisions/{revision['id']}"
    (item,) = person.upload(f"{address}/files", b"x", name="x.zip", kind="other")["files"]
    person.delete(f"/pcb-files/{item['id']}")
    assert person.get(address)["files"] == []


def test_changing_a_pcb(ada, ben, part) -> None:
    board, person = world.released_board(ada, ben, "Control", "A", {part.kpn: 1}), Api(ada)
    address = f"/pcbs/{board.pcb.pk}"
    data = {"name": "Control board", "version": person.get(address)["version"], "reason": "Clearer"}
    assert person.put(address, data)["name"] == "Control board"
    twice = person.post("/pcbs", {"name": "control board"}, expect=422)
    assert twice["detail"] == "There is already a PCB with this name."


def test_files_are_downloaded_as_they_were(ada, ben, viewer, part) -> None:
    person = Api(ada)
    draft = world.new_board(ada, "Control", "A", {part.kpn: 1})
    address = f"/pcb-revisions/{draft.pk}"
    (item,) = person.upload(f"{address}/files", b"gerber", name="Größe.zip", kind="other")["files"]
    world.approve_it(ada, ben, draft)
    answer = person.get(f"/pcb-files/{item['id']}")
    assert b"".join(answer.streaming_content) == b"gerber"
    assert answer["Content-Disposition"].startswith("attachment")
    assert answer["Content-Type"] == "application/octet-stream"
    answer = person.get(f"{address}/bom-file")
    assert b"".join(answer.streaming_content) == world.bom_text({part.kpn: 1}).encode()

    kept = person.post(f"{address}/bom-downloads")
    assert kept["by"]["name"] == "ada" and BomDownload.objects.count() == 1
    assert person.get(f"{address}/bom-downloads") == [kept]
    answer = person.get(f"/bom-downloads/{kept['id']}")
    assert len(b"".join(answer.streaming_content)) > 1000  # a spreadsheet
    for path in (f"/pcb-files/{item['id']}", f"{address}/bom-file", f"/bom-downloads/{kept['id']}"):
        Api(viewer).get(path, expect=403)


def test_what_changed_in_a_revision(ada, ben, resistors, part) -> None:
    other = world.approved_part(ada, ben, resistors, "Other")
    first = world.released_board(ada, ben, "Control", "A", {part.kpn: 2})
    second = world.new_board(ada, Pcb.objects.get(), "B", {part.kpn: 3, other.kpn: 1})
    person = Api(ben)
    found = person.get(f"/pcb-revisions/{second.pk}/comparison")
    changes = found["changes"]
    assert changes["base"]["name"] == "A" and changes["unchanged"] == 0
    assert [(one["kpn"], one["after"]) for one in changes["added"]] == [(other.kpn, "1")]
    assert [(one["before"], one["after"]) for one in changes["changed"]] == [("2", "3")]
    assert [one["name"] for one in found["others"]] == ["A"]
    assert person.get(f"/pcb-revisions/{first.pk}/comparison")["changes"] is None
    back = person.get(f"/pcb-revisions/{first.pk}/comparison", base_id=str(second.pk))
    assert [one["kpn"] for one in back["changes"]["deleted"]] == [other.kpn]
