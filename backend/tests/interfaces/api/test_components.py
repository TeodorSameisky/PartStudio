"""What the page in KiCad's panel shows and places."""

import base64
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from partstudio.domain.cad.kicad.sexpr import fields_of, parse
from partstudio.domain.cad.kicad.symbols import read_library
from partstudio.domain.cad.packages import build_package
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
from tests import world
from tests.interfaces.api.client import Api

LIST = "/kicad/components"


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


def placed(api, kpn):
    """The files as KiCad reads them."""
    answer = api.get(f"{LIST}/{kpn}/files")
    assert answer["library"] == "partstudio"
    return {
        file["type"]: (file["name"], base64.b64decode(file["content"]))
        for file in json.loads(base64.b64decode(answer["data"]))
    }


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
    assert shown["mpns"] == [{"manufacturer": "Vishay", "mpn": "CRCW0603"}]
    assert shown["pads"] == {} and shown["footprint_installed"] is False


def test_what_kicad_places(api, resistor, settings):
    files = placed(api, "1102-001")
    name, content = files["symbol"]
    assert name == "1102-001"
    [text] = read_library(content).texts.values()
    texts = {title: field.values[-1] for title, field in fields_of(parse(text)).items()}
    assert texts == {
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
    assert set(placed(api, "1102-001")) == {"symbol", "footprint"}
    assert api.client.get(f"/kicad/{key}/PartStudio-{version}.zip").status_code == 200
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is True
    assert set(placed(api, "1102-001")) == {"symbol"}
    # A newer version of the footprint is not in this package yet.
    world.approve_it(ada, ben, world.next_footprint(ada, pads=("1", "2", "3")))
    assert api.get(f"{LIST}/1102-001")["footprint_installed"] is False
    assert set(placed(api, "1102-001")) == {"symbol", "footprint"}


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
    assert set(placed(api, "1102-001")) == {"symbol"}


def test_names_that_kicad_does_not_accept(ada, ben, boss, make_user, resistors, api):
    importer = make_user("importer", "import.run", "part.view", "part.draft", "part.submit")
    berlin = save_organisation(boss, name="Berlin", takes_existing=True)
    identity = PartIdentity(berlin, resistors, "10K/1%")
    part = create_existing_part(importer, identity, PartContent("Old resistor"))
    world.approve_it(importer, ben, part.shown)
    world.cad_for(ada, ben, part)
    assert placed(api, "10K~2F1~25")["symbol"][0] == "10K_1_"


def test_only_what_a_new_design_should_use(ada, ben, resistor, api):
    stop_using(ada, resistor, reason="Too old")
    assert api.get(LIST)["total"] == 0
    api.get(f"{LIST}/1102-001", expect=404)
    api.get(f"{LIST}/1102-001/files", expect=404)


def test_the_files_need_the_right_to_download(viewer, resistor):
    api = Api(viewer)
    assert api.get(LIST)["total"] == 1
    api.get(f"{LIST}/1102-001/files", expect=403)
