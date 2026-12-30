"""KiCad's HTTP library. The format was checked with KiCad 11, see docs/architecture/kicad.md."""

import gzip
import json

import pytest

from partstudio.domain.cad.models import LibraryItem
from partstudio.domain.cad.revisions import Choice, choose_for_part
from partstudio.domain.parts.categories import create_category
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.parts.revisions import stop_using
from tests import cad_files, world

ROOT = "/kicad/library/v1"


@pytest.fixture
def resistor(ada, ben, boss, resistors):
    ohms = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω")
    part = world.approved_part(ada, ben, resistors, "Resistor 10k", {ohms.pk: "10k"})
    world.cad_for(ada, ben, part)
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "CRCW0603"))
    return part


def test_what_kicad_gets(kicad, resistor, settings):
    assert kicad.get(f"{ROOT}/") == {"categories": "", "parts": ""}
    assert kicad.get(f"{ROOT}/categories.json") == [
        {"id": "1102", "name": "1102 Resistors", "description": ""}
    ]
    [part] = kicad.get(f"{ROOT}/parts/category/1102.json")
    assert part == {
        "id": str(resistor.pk),
        "name": "1102-001",
        "description": "Resistor 10k",
        "keywords": "CRCW0603",
        "symbolIdStr": "PCM_PartStudio:R",
        "exclude_from_bom": "False",
        "exclude_from_board": "False",
        "exclude_from_sim": "False",
        "fields": {
            "reference": {"value": "R", "visible": "True"},
            "value": {"value": "10 kΩ", "visible": "True"},
            "footprint": {"value": "PCM_PartStudio:R_0603", "visible": "False"},
            "datasheet": {"value": f"{settings.BASE_URL}/parts/1102-001", "visible": "False"},
            "description": {"value": "Resistor 10k", "visible": "False"},
            "KPN": {"value": "1102-001", "visible": "False"},
            "Resistance": {"value": "10 kΩ", "visible": "False"},
        },
    }
    assert kicad.get(f"{ROOT}/parts/{resistor.pk}.json") == part


def test_kicad_only_understands_texts(kicad, resistor):
    """It gives up the whole category if a number or an empty value is among them."""

    def texts(value):
        if isinstance(value, dict):
            return all(texts(one) for one in value.values())
        return isinstance(value, str)

    [part] = kicad.get(f"{ROOT}/parts/category/1102.json")
    assert texts(part)


def test_a_part_that_is_neither_on_the_board_nor_simulated(kicad, ada, ben, part):
    symbol = cad_files.symbol("Label", simulated=False)
    files = [world.File("lib.kicad_sym", cad_files.library(symbol))]
    world.cad_for(ada, ben, part, files)
    [shown] = kicad.get(f"{ROOT}/parts/category/1102.json")
    assert shown["exclude_from_board"] == "True" and shown["exclude_from_sim"] == "True"
    assert shown["fields"]["footprint"]["value"] == ""


def test_a_symbol_that_was_stored_before_this_was_known(kicad, ada, ben, part):
    draft = world.new_cad(ada, part)
    symbol = draft.versions.get(item__kind="symbol")
    del symbol.facts["exclude_from_sim"]
    symbol.save()
    world.approve_it(ada, ben, draft)
    [shown] = kicad.get(f"{ROOT}/parts/category/1102.json")
    assert shown["exclude_from_sim"] == "False"


def test_parameters_cannot_replace_what_kicad_needs(kicad, ada, ben, boss, resistors):
    names = ("Value", "Footprint", "Kpn", "Power")
    given = [save_parameter(boss, resistors, name=name, kind="text") for name in names]
    values = {parameter.pk: "wrong" for parameter in given}
    part = world.approved_part(ada, ben, resistors, "Resistor", values)
    world.cad_for(ada, ben, part)
    [shown] = kicad.get(f"{ROOT}/parts/category/1102.json")
    wrong = [name for name, field in shown["fields"].items() if field["value"] == "wrong"]
    assert wrong == ["Power"]


def test_parts_not_to_be_used_stay_for_the_designs_that_have_them(kicad, ada, ben, resistor):
    second = world.approved_part(ada, ben, resistor.category, "Better resistor")
    assert [one["id"] for one in kicad.get(f"{ROOT}/categories.json")] == ["1102"]
    stop_using(ada, resistor, reason="Too old", replaced_by=second.kpn)
    assert [one["name"] for one in kicad.get(f"{ROOT}/categories.json")] == ["Do not use"]
    symbol, footprint = LibraryItem.objects.get(name="R"), LibraryItem.objects.get(name="R_0603")
    choice = choose_for_part(ada, second, None, Choice(symbol, footprint))
    world.approve_it(ada, ben, choice)
    assert [one["id"] for one in kicad.get(f"{ROOT}/categories.json")] == ["1102", "do-not-use"]
    assert [one["name"] for one in kicad.get(f"{ROOT}/parts/category/1102.json")] == ["1102-002"]
    [old] = kicad.get(f"{ROOT}/parts/category/do-not-use.json")
    assert old["name"] == "1102-001" and old["description"].startswith("Do not use, replaced by")


def test_only_categories_with_parts_are_listed(kicad, boss, resistor):
    create_category(boss, code="1103", name="Capacitors")
    assert [one["id"] for one in kicad.get(f"{ROOT}/categories.json")] == ["1102"]
    assert kicad.get(f"{ROOT}/parts/category/1103.json") == []


def test_a_large_category_is_packed(kicad, resistor):
    path = f"{ROOT}/parts/category/1102.json"
    answer = kicad.client.get(
        path, headers={"Authorization": f"Token {kicad.key}", "Accept-Encoding": "gzip,deflate"}
    )
    assert answer["Content-Encoding"] == "gzip"
    assert json.loads(gzip.decompress(answer.content)) == kicad.get(path)


# --- The file for KiCad ----------------------------------------------------


def test_the_file_connects_the_computer(kicad, settings):
    answer = kicad.client.get(f"/kicad/{kicad.key}/PartStudio.kicad_httplib")
    assert answer["Content-Disposition"] == 'attachment; filename="PartStudio.kicad_httplib"'
    source = answer.json()["source"]
    assert source["root_url"] == f"{settings.BASE_URL}/kicad/library"
    assert source["token"] == kicad.key
    assert kicad.client.get("/kicad/wrong/PartStudio.kicad_httplib").status_code == 401
