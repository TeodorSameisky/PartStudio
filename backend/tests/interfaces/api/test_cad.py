"""CAD data and the library through the API, as the app uses it."""

import pytest

from partstudio.domain.cad.kicad.scene import SCENE
from partstudio.domain.cad.models import ItemVersion, LibraryItem, ModelView
from partstudio.domain.cad.tasks import make_views
from partstudio.domain.cad.uploads import File
from tests import cad_files as kicad
from tests import world
from tests.interfaces.api.client import Api


def address(part, more=""):
    return f"/parts/{part.kpn}/cad{more}"


def library_id(name):
    return LibraryItem.objects.get(name=name).pk


def symbols(*names, **parts):
    return File("lib.kicad_sym", kicad.library(*(kicad.symbol(name, **parts) for name in names)))


def test_from_the_upload_to_the_approval(ada, ben, part):
    mine, theirs = Api(ada), Api(ben)
    empty = mine.get(address(part))
    assert empty["approved"] is None and empty["open"] is None and empty["can_edit"]
    assert empty["automatic_value"] == part.shown.description

    found = mine.upload_files(address(part, "/files"), world.cad_files())["open"]
    assert (found["symbol"]["name"], found["footprint"]["name"]) == ("R", "R_0603")
    assert [pin["number"] for pin in found["symbol"]["symbol"]["pins"]] == ["1", "2"]
    assert found["footprint"]["footprint"]["pads"] == 2
    assert not found["needs_reason"] and not found["with_part"] and not found["errors"]

    review = f"/reviews/cad_revision/{found['id']}"
    mine.post_form(f"{review}/steps", {"action": "submit", "version": found["version"]})
    assert not mine.get(address(part))["can_edit"]
    waiting = theirs.get("/reviews")["waiting"][0]
    assert (waiting["name"], waiting["about"]) == (f"CAD data of {part}", part.shown.description)
    panel = theirs.get(review)
    assert panel["item"] == f"/parts/{part.kpn}" and panel["along"] == []
    theirs.post_form(f"{review}/steps", {"action": "approve", "version": panel["version"]})

    found = theirs.get(address(part))
    assert found["open"] is None and found["approved"]["symbol"]["approved"]
    assert found["approved"]["value"] == "" and not found["can_edit"] and found["can_download"]
    actions = [event["action"] for event in mine.get(f"/parts/{part.kpn}/history")["items"]]
    assert actions[:2] == ["Approved", "Sent for approval"]
    assert "Symbol or footprint uploaded" in actions


def test_pictures(ada, part):
    api = Api(ada)
    found = api.upload_files(address(part, "/files"), world.cad_files())["open"]
    for item in (found["symbol"], found["footprint"]):
        drawing = api.get(f"/cad-versions/{item['id']}/drawing", v=item["drawing"])
        assert drawing["Content-Type"] == "image/svg+xml" and drawing.content.startswith(b"<svg")
        assert b">1</text>" in drawing.content and b">2</text>" in drawing.content
        assert "default-src 'none'" in drawing["Content-Security-Policy"]
        assert "immutable" in drawing["Cache-Control"]
        assert drawing["X-Content-Type-Options"] == "nosniff"

        places = api.client.get(f"/api/v1/cad-versions/{item['id']}/spots?v={item['drawing']}")
        shown = "{x:g} {y:g} {width:g} {height:g}".format(**places.json()["view"])
        assert f'viewBox="{shown}"'.encode() in drawing.content
        spots = places.json()["spots"]
        assert [spot["numbers"] for spot in spots] == [["1"], ["2"]]
        (place,) = spots[0]["places"]
        assert f'd="{place["lines"][0]["path"]}"'.encode() in drawing.content
        assert "1" in [text["text"] for text in place["texts"]]
        assert "immutable" in places["Cache-Control"]

    view = f"/cad-versions/{found['footprint']['id']}/view"
    assert found["footprint"]["footprint"]["model"]["state"] == "waiting"
    source = ItemVersion.objects.get(pk=found["footprint"]["id"]).file
    ModelView.objects.create(source=source, drawing=SCENE)  # the worker has begun
    model = api.get(address(part))["open"]["footprint"]["footprint"]["model"]
    assert (model["state"], model["problem"]) == ("waiting", "")
    api.get(view, expect=404)
    make_views()
    model = api.get(address(part))["open"]["footprint"]["footprint"]["model"]
    assert (model["state"], model["size"]) == ("ready", [1.6, 0.8, 0.45]) and model["view"]
    answer = api.get(view)
    assert answer["Content-Type"] == "model/gltf-binary"
    assert b"".join(answer.streaming_content).startswith(b"glTF")


def test_the_convention_of_kicad(ada, viewer, part, settings):
    found = Api(ada).upload_files(address(part, "/files"), world.cad_files())["open"]
    address_of_rules = f"/cad-versions/{found['footprint']['id']}/klc"
    findings = Api(viewer).get(address_of_rules)  # everybody who sees the part
    (keywords,) = [one for one in findings if one["text"] == "There are no keywords."]
    assert keywords == {
        "rule": "F9.1",
        "link": "https://klc.kicad.org/footprint/f9/f9.1/",
        "text": "There are no keywords.",
        "must": False,
        "numbers": [],
    }
    settings.KLC_EXCEPT = frozenset({"F9.1"})
    assert "F9.1" not in [one["rule"] for one in Api(viewer).get(address_of_rules)]


def test_files_for_kicad(ada, viewer, part):
    found = Api(ada).upload_files(address(part, "/files"), world.cad_files())["open"]
    answer = Api(ada).get(f"/cad-versions/{found['footprint']['id']}/file")
    assert 'filename="R_0603.kicad_mod"' in answer["Content-Disposition"]
    assert b"kicad-embed://R_0603.step" in b"".join(answer.streaming_content)
    Api(viewer).get(f"/cad-versions/{found['symbol']['id']}/file", expect=403)
    assert Api(viewer).get(address(part))["open"]["symbol"]["name"] == "R"


def test_a_model_that_comes_with_kicad(ada, part):
    theirs = "${KICAD11_3DMODEL_DIR}/R.3dshapes/R_0603.step"
    files = [File("R_0603.kicad_mod", kicad.footprint(models=[theirs]))]
    found = Api(ada).upload_files(address(part, "/files"), files)["open"]
    model = found["footprint"]["footprint"]["model"]
    assert (model["name"], model["state"]) == ("R_0603.step", "missing")
    assert model["problem"].startswith("This 3D model comes with KiCad")


def test_questions(ada, ben, part, resistors):
    api = Api(ada)
    several = api.upload_files(address(part, "/files"), [symbols("A", "B")], expect=409)
    assert several["code"] == "needs_confirmation" and several["choices"] == ["A", "B"]
    api.upload_files(address(part, "/files"), [symbols("A", "B")], symbol="B")

    world.cad_for(ada, ben, world.approved_part(ada, ben, resistors, "Other"))
    other = world.approved_part(ada, ben, resistors, "Third")
    file = symbols("R", fields={"Description": "Better"})
    doubt = api.upload_files(address(other, "/files"), [file], expect=409)
    assert doubt["doubts"] == ["The library already has another symbol R. One part uses it."]
    assert doubt["choices"] == []
    found = api.upload_files(address(other, "/files"), [file], same_name="new_version")["open"]
    assert (found["symbol"]["number"], found["needs_reason"]) == (2, True)


def test_choosing_from_the_library(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    other = world.approved_part(ada, ben, resistors, "Other")
    api = Api(ada)
    rows = api.get("/library", kind="symbol", q="r")
    assert [(row["name"], row["parts"], row["connections"]) for row in rows["items"]] == [
        ("R", 1, 2)
    ]
    choice = {"symbol": rows["items"][0]["id"], "footprint": None, "value": "10k"}
    found = api.put(address(other), choice)["open"]
    assert (found["symbol"]["name"], found["footprint"], found["value"]) == ("R", None, "10k")
    api.put(address(other), choice, expect=409)  # somebody else began meanwhile
    wrong = {**choice, "footprint": choice["symbol"], "version": found["version"]}
    assert "footprint" in api.put(address(other), wrong, expect=422)["fields"]


def test_the_cad_data_of_a_new_part_is_shown_with_its_review(ada, ben, draft_part):
    api = Api(ada)
    cad = api.upload_files(address(draft_part, "/files"), world.cad_files())["open"]
    assert cad["with_part"]
    review = f"/reviews/part_revision/{draft_part.shown.pk}"
    (along,) = api.get(review)["along"]
    assert (along["kind"], along["id"]) == ("cad_revision", cad["id"])
    alone = api.get(f"/reviews/cad_revision/{cad['id']}")
    assert alone["decided_with"]["id"] == str(draft_part.shown.pk)
    change = Api(ben).get(f"/cad-changes/{cad['id']}")
    assert change["part"]["kpn"] == draft_part.kpn and change["before"] is None
    assert [item["now"]["name"] for item in change["items"]] == ["R", "R_0603"]


def test_a_change_of_the_library(ada, ben, part):
    world.cad_for(ada, ben, part)
    api = Api(ada)
    files = [symbols("C", "L"), File("C_0603.kicad_mod", kicad.footprint("C_0603"))]
    change = api.upload_files("/cad-changes", files, change_reason="More", expect=201)
    assert (change["name"], change["part"], change["content"]) == ("More", None, None)
    where = f"/cad-changes/{change['id']}"
    more = [symbols("R", fields={"Description": "Better"})]
    api.upload_files(f"{where}/files", more, version=change["version"], expect=409)
    change = api.upload_files(
        f"{where}/files", more, version=change["version"], same_name="new_version"
    )
    names = [item["now"]["name"] for item in change["items"]]
    assert names == ["C", "L", "R", "C_0603"]
    better = change["items"][2]
    assert better["before"]["number"] == 1 and better["parts"] == 1
    assert better["differences"] == ["The description is new: Better."]
    assert {pair["name"]: pair["parts"] for pair in change["pairs"]} == {
        "R with R_0603": 1,
        **dict.fromkeys(("C", "L", "C_0603"), 0),
    }
    api.delete(f"/cad-versions/{change['items'][1]['now']['id']}")
    change = api.get(where)
    change = api.put(where, {"version": change["version"], "change_reason": "Better R"})
    assert change["name"] == "Better R" and len(change["items"]) == 3
    assert api.get(f"/reviews/cad_revision/{change['id']}")["item"] == "/library"


def test_the_page_of_a_footprint(ada, ben, viewer, part):
    world.cad_for(ada, ben, part)
    where = f"/library/{library_id('R_0603')}"
    found = Api(viewer).get(where)
    assert (found["name"], found["parts"], found["can_edit"]) == ("R_0603", 1, False)
    assert Api(viewer).get(f"{where}/parts")["items"] == [
        {"kpn": part.kpn, "description": part.shown.description}
    ]
    api = Api(ada)
    better = [File("better.step", kicad.step(2))]
    change = api.upload_files(f"{where}/versions", better, change_reason="Better", expect=201)
    assert change["items"][0]["differences"] == [
        "The 3D model was R_0603.step and is now better.step."
    ]
    found = api.get(where)
    assert [(row["number"], row["state"]) for row in found["versions"]] == [
        (2, "draft"),
        (1, "approved"),
    ]
    assert not found["can_edit"]  # one change at a time


def test_what_a_decided_change_showed_stays_the_same(ada, ben, part):
    first = world.cad_for(ada, ben, part)
    api = Api(ada)
    file = [symbols("R", fields={"Description": "Better"})]
    where = f"/library/{library_id('R')}/versions"
    second = api.upload_files(where, file, change_reason="Better", expect=201)
    second = api.get(f"/reviews/cad_revision/{second['id']}")
    steps = f"/reviews/cad_revision/{second['id']}/steps"
    api.post_form(steps, {"action": "submit", "version": second["version"]})
    version = api.get(f"/reviews/cad_revision/{second['id']}")["version"]
    Api(ben).post_form(steps, {"action": "approve", "version": version})
    old, new = api.get(f"/cad-changes/{first.pk}"), api.get(f"/cad-changes/{second['id']}")
    assert old["content"]["symbol"]["number"] == 1 and old["before"] is None
    assert new["items"][0]["before"]["number"] == 1 and new["pairs"] == []


def test_the_search_finds_symbols(ada, ben, part):
    world.cad_for(ada, ben, part)
    found = Api(ada).get("/search", q="R_0603")
    (area,) = [one for one in found["areas"] if one["area"] == "library"]
    assert area["items"][0]["link"] == f"/library/{library_id('R_0603')}" == found["only"]


@pytest.mark.parametrize("path", ["/library", "/library/{id}", "/cad-changes/{change}"])
def test_without_the_privilege(nobody, ada, part, path):
    draft = world.new_cad(ada, part)
    path = path.format(id=library_id("R"), change=draft.pk)
    Api(nobody).get(path, expect=403)
