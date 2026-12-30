"""What the page in KiCad's panel shows and places: approved parts, and parts in review."""

import base64
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from partstudio.domain.cad.kicad.sexpr import fields_of, parse
from partstudio.domain.cad.kicad.symbols import read_library
from partstudio.domain.cad.packages import build_package
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.numbering import save_organisation
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.parts.revisions import (
    PartContent,
    PartIdentity,
    create_existing_part,
    stop_using,
)
from partstudio.platform.connections.models import ToolKey
from partstudio.platform.connections.tool_keys import create_key
from partstudio.platform.reviews.steps import send_back, submit
from tests import world
from tests.interfaces.api.client import Api

LIST, REVIEWS = "/kicad/components", "/kicad/reviews"


@pytest.fixture
def resistor(ada, ben, boss, resistors):
    ohms = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω")
    part = world.approved_part(ada, ben, resistors, "Resistor 10k", {ohms.pk: "10k"})
    world.cad_for(ada, ben, part)
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "CRCW0603"))
    return part


@pytest.fixture
def api(ada):
    return Api(ada)


def placed(api, address, library="partstudio"):
    """The files as KiCad reads them."""
    answer = api.get(f"{address}/files")
    assert answer["library"] == library
    return {
        file["type"]: (file["name"], base64.b64decode(file["content"]))
        for file in json.loads(base64.b64decode(answer["data"]))
    }


def fields_in(symbol):
    [text] = read_library(symbol).texts.values()
    return fields_of(parse(text))


def test_the_list_and_one_of_them(api, resistor):
    assert api.get(LIST)["items"] == [
        {"kpn": "1102-001", "value": "10 kΩ", "description": "Resistor 10k"}
    ]
    assert api.get(LIST, q="crcw", category="1102")["total"] == 1
    assert api.get(LIST, q="crcw", category="1101")["total"] == 0
    shown = api.get(f"{LIST}/1102-001")
    assert (shown["category"], shown["value"]) == ("Resistors", "10 kΩ")
    assert (shown["symbol"]["name"], shown["footprint"]["name"]) == ("R", "R_0603")
    assert shown["values"] == [{"name": "Resistance", "value": "10 kΩ"}]
    assert shown["mpns"] == [{"manufacturer": "Vishay", "mpn": "CRCW0603", "approved": True}]
    assert shown["pads"] == {} and shown["footprint_installed"] is False


def test_what_kicad_places(api, resistor, settings):
    files = placed(api, f"{LIST}/1102-001")
    name, content = files["symbol"]
    assert name == "1102-001"
    assert {title: field.values[-1] for title, field in fields_in(content).items()} == {
        "Reference": "R",
        "Value": "10 kΩ",
        "Footprint": "PCM_PartStudio:R_0603",
        "Datasheet": f"{settings.BASE_URL}/parts/1102-001",
        "Description": "Resistor 10k",
        "KPN": "1102-001",
        "Resistance": "10 kΩ",
    }
    name, content = files["footprint"]
    assert name == "R_0603" and content.startswith(b"(kicad_footprint_lib")


def test_a_footprint_that_the_computer_has_is_not_copied(ada, ben, api, resistor):
    key = create_key(ada, "Laptop")[1]
    build_package()
    package = api.client.get(f"/kicad/{key}/repository.json").json()["packages"]["url"]
    version = package.rpartition("packages-")[2].removesuffix(".json")
    assert set(placed(api, f"{LIST}/1102-001")) == {"symbol", "footprint"}
    assert api.client.get(f"/kicad/{key}/PartStudio-{version}.zip").status_code == 200
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is True
    assert set(placed(api, f"{LIST}/1102-001")) == {"symbol"}
    # A newer version of the footprint is not in this package yet.
    world.approve_it(ada, ben, world.next_footprint(ada, pads=("1", "2", "3")))
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is False
    assert set(placed(api, f"{LIST}/1102-001")) == {"symbol", "footprint"}


def test_the_computer_used_last_decides(ada, api, resistor):
    now = timezone.now()
    first, second = (create_key(ada, name)[0] for name in ("Laptop", "Desk"))

    def used(key, ago, package):
        at = now - timedelta(minutes=ago)
        ToolKey.objects.filter(pk=key.pk).update(last_used_at=at, package_at=package)

    used(first, 60, now)
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is True
    used(second, 1, None)  # has no package
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is False


def test_a_part_without_a_footprint(ada, ben, part, api):
    world.cad_for(ada, ben, part, world.cad_files()[:1])
    assert api.get(f"{LIST}/1102-001")["footprint"] is None
    assert set(placed(api, f"{LIST}/1102-001")) == {"symbol"}


def test_names_that_kicad_does_not_accept(ada, ben, boss, make_user, resistors, api):
    importer = make_user("importer", "import.run", "part.view", "part.draft", "part.submit")
    berlin = save_organisation(boss, name="Berlin", takes_existing=True)
    identity = PartIdentity(berlin, resistors, "10K/1%")
    part = create_existing_part(importer, identity, PartContent("Old resistor"))
    world.approve_it(importer, ben, part.shown)
    world.cad_for(ada, ben, part)
    assert placed(api, f"{LIST}/10K~2F1~25")["symbol"][0] == "10K_1_"


def test_only_what_a_new_design_should_use(ada, ben, resistor, api):
    stop_using(ada, resistor, reason="Too old")
    assert api.get(LIST)["total"] == 0
    api.get(f"{LIST}/1102-001", expect=404)
    api.get(f"{LIST}/1102-001/files", expect=404)


def test_the_files_need_the_right_to_download(viewer, resistor):
    api = Api(viewer)
    assert api.get(LIST)["total"] == 1
    api.get(f"{LIST}/1102-001/files", expect=403)


# --- In review -------------------------------------------------------------


@pytest.fixture
def waiting(ada, ben, boss, resistors):
    """A new part that Ada sent to Ben, with its CAD data and an MPN."""
    ohms = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω")
    part = world.new_part(ada, resistors, "Resistor 10k", {ohms.pk: "10k"})
    world.new_cad(ada, part)
    propose_mpn(ada, part, world.approved_mpn(ada, ben, "CRCW0603"))
    return submit(ada, part.shown, part.shown.version, to=ben)


def address_of(review, kpn="1102-001"):
    return f"{REVIEWS}/{review.AUDIT_TYPE}/{review.pk}/{kpn}"


def listed(api):
    """What is in each list: the part, what is reviewed and the state."""
    return {
        name: [(row["kpn"], row["what"], row["state"], row["returned"]) for row in rows]
        for name, rows in api.get(REVIEWS).items()
    }


def test_everybody_sees_the_reviews_that_are_theirs(ada, ben, make_user, waiting):
    other = make_user("other", "part.view", "part.approve", "source.approve", "cad.approve")
    new = ("1102-001", "New part", "in_review", False)
    assert listed(Api(ada)) == {"waiting": [], "others": [], "own": [new]}
    assert listed(Api(ben)) == {"waiting": [new], "others": [], "own": []}
    assert listed(Api(other)) == {"waiting": [], "others": [new], "own": []}
    send_back(ben, waiting, waiting.version, text="Too large")
    returned = ("1102-001", "New part", "draft", True)
    assert listed(Api(ada)) == {"waiting": [], "others": [], "own": [returned]}
    assert listed(Api(ben)) == {"waiting": [], "others": [], "own": []}


def test_every_kind_of_change_says_what_it_is(ada, ben, api, resistor):
    world.change(ada, resistor, description="Resistor 12k")
    world.new_cad(ada, resistor, world.cad_files("R2", "R_0805"))
    world.next_footprint(ada)
    world.new_mpn(ada, "RC0603")  # nothing to place
    rows = api.get(REVIEWS)["own"]
    assert {(row["what"], row["description"]) for row in rows} == {
        ("Revision 2", "Resistor 12k"),
        ("CAD data", "Resistor 10k"),
        ("Better", "Resistor 10k"),  # the reason for the new version
    }


def test_one_of_them(ben, waiting):
    shown = Api(ben).get(address_of(waiting))
    assert (shown["kpn"], shown["value"], shown["category"]) == ("1102-001", "10 kΩ", "Resistors")
    assert not shown["symbol"]["approved"] and not shown["footprint"]["approved"]
    assert shown["mpns"] == [{"manufacturer": "Vishay", "mpn": "CRCW0603", "approved": False}]
    assert (shown["reason"], shown["footprint_installed"]) == ("", False)


def test_the_reason_and_what_stays(ada, api, resistor):
    shown = api.get(address_of(world.next_footprint(ada)))
    assert shown["reason"] == "Better"
    assert (shown["symbol"]["approved"], shown["footprint"]["approved"]) == (True, False)
    assert (shown["symbol"]["number"], shown["footprint"]["number"]) == (1, 2)


def test_what_kicad_places_for_a_review(ben, waiting, settings):
    """In a library of its own, so that it never replaces what is approved."""
    files = placed(Api(ben), address_of(waiting), "partstudio_review")
    name, content = files["symbol"]
    assert name == "1102-001"
    fields = fields_in(content)
    review = f"{settings.BASE_URL}/reviews/part_revision/{waiting.pk}"
    assert fields["Datasheet"].values[-1] == review
    assert fields["Approval"].values[-1] == "Not approved" and not fields["Approval"].says("hide")
    assert (fields["Value"].values[-1], fields["KPN"].values[-1]) == ("10 kΩ", "1102-001")
    assert files["footprint"][0] == "R_0603"


def test_a_parameter_with_the_name_of_the_mark(ada, ben, boss, api, resistors):
    safety = world.parameter(boss, resistors, "Approval")
    part = world.approved_part(ada, ben, resistors, "Fuse resistor", {safety.pk: "UL 1412"})
    world.cad_for(ada, ben, part)
    fields = fields_in(placed(api, f"{LIST}/1102-001")["symbol"][1])
    assert fields["Approval"].values[-1] == "UL 1412" and fields["Approval"].says("hide")
    address = address_of(world.change(ada, part, description="Better resistor"))
    fields = fields_in(placed(api, address, "partstudio_review")["symbol"][1])
    assert fields["Approval"].values[-1] == "Not approved" and not fields["Approval"].says("hide")


def test_a_review_that_is_over(ada, ben, waiting):
    api = Api(ben)
    world.approve_it(ada, ben, waiting)
    for address in (address_of(waiting), f"{address_of(waiting)}/files"):
        assert api.get(address, expect=409)["detail"] == "This is already decided."
    assert api.get(LIST)["total"] == 1


def test_only_what_belongs_to_the_review(ada, ben, api, waiting, part):
    api.get(address_of(waiting, part.kpn), expect=404)
    mpn = world.new_mpn(ada, "RC0603")
    api.get(address_of(mpn), expect=404)
    api.get(f"{REVIEWS}/something/{waiting.pk}/1102-001", expect=404)


def test_who_may_see_and_place_them(ada, make_user, viewer, waiting):
    board = world.new_board(ada, "Main", "A", {"1102-001": 1})
    parts_only = Api(make_user("parts only", "part.view"))
    parts_only.get(address_of(board), expect=403)
    assert parts_only.get(address_of(waiting))["kpn"] == "1102-001"
    Api(viewer).get(f"{address_of(waiting)}/files", expect=403)
    Api(make_user("somebody")).get(REVIEWS, expect=403)
