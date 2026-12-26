import pytest

from partstudio.core.errors import Invalid
from partstudio.domain.cad.kicad import embedded
from partstudio.domain.cad.kicad.footprints import (
    footprint_facts,
    footprint_in,
    read_footprint,
    with_models,
)
from partstudio.domain.cad.kicad.sexpr import parse
from tests.cad_files import footprint, library, pad, step, symbol

HERE = "kicad-embed://"
THEIRS = "${KICAD11_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_0603.step"


def read(name="R_0603", **parts):
    return read_footprint(name, footprint(name, **parts))


def models(item):
    """The 3D models as the footprint names them, and what is in the file."""
    node = footprint_in(parse(item.text))
    inside = {name: embedded.content_of(file) for name, file in embedded.files_in(node).items()}
    return [model.values[0] for model in node.all("model")], inside


@pytest.mark.parametrize("header", [True, False])
def test_both_ways_to_write_a_footprint(header):
    """KiCad 11 writes a header around it."""
    item = read(header=header, version=20261217 if header else 20260206)
    assert footprint_facts(item.text)["pads"] == ["1", "2"]
    assert item.fingerprint == read().fingerprint


def test_the_name_of_the_file_counts():
    item = read_footprint("Mine", footprint("Other"))
    assert item.name == "Mine" and '(footprint "Mine"' in item.text


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"", "damaged"),
        (b'(module "R" (layer F.Cu))', "old version of KiCad"),
        (library(symbol("R")), "not a footprint"),
        (footprint(version=20240108, saved_by="8.0"), "old version of KiCad"),
        (footprint(saved_by="12.0"), "newer than 11"),
        (footprint()[:-2], "damaged"),
        (b'(kicad_footprint_lib (version 20261217) (generator_version "11.0"))', "exactly one"),
    ],
)
def test_other_files_are_refused(content, problem):
    with pytest.raises(Invalid, match=problem):
        read_footprint("R", content)


def test_what_belongs_to_a_part_is_left_out():
    item = read(fields={"Datasheet": "https://a.example", "Manufacturer": "Yageo"})
    assert item.left_out == ("Manufacturer",)
    assert "example" not in item.text and "Yageo" not in item.text


def test_facts():
    pads = [pad("A1"), pad("A2", 0.5), pad("B10", 0.5, 2), pad("1", 5, 5, drill=0.8)]
    hole = '(pad "" np_thru_hole circle (at 9 9) (size 1 1) (drill 1) (layers "*.Mask"))'
    facts = footprint_facts(read(pads=[*pads, pad("A1", 0, 3), hole], models=[THEIRS]).text)
    assert facts["pads"] == ["1", "A1", "A2", "B10"]
    assert (facts["smd"], facts["through_hole"], facts["holes"]) == (4, 1, 1)
    assert (facts["pitch"], facts["size"], facts["body"]) == (0.5, [2.96, 1.46], None)
    (model,) = facts["models"]
    assert model["name"] == "R_0603.step" and model["with_kicad"]
    assert not model["inside"] and not model["hidden"]
    assert facts["description"] == "A footprint"


# --- 3D models -------------------------------------------------------------


def test_a_model_gets_into_a_footprint_without_one():
    item = with_models(read(), {"body.step": step()})
    assert models(item) == ([f"{HERE}body.step"], {"body.step": step()})


@pytest.mark.parametrize("path", ["C:\\\\3D\\\\Body.STEP", "${KIPRJMOD}/other.wrl", THEIRS])
def test_a_model_takes_the_place_of_a_path(path):
    """By the same name, or because the footprint has only one model."""
    item = with_models(read(models=[path]), {"body.step": step()})
    assert models(item) == ([f"{HERE}body.step"], {"body.step": step()})


def test_a_new_model_replaces_the_one_in_the_file():
    first = with_models(read(), {"body.step": step()})
    second = with_models(first, {"better.step": step(height=0.5)})
    assert models(second) == ([f"{HERE}better.step"], {"better.step": step(height=0.5)})
    assert second.fingerprint != first.fingerprint


def test_a_model_in_the_file_stays():
    item = with_models(read(), {"body.step": step()})
    again = read_footprint("R_0603", item.content)
    assert with_models(again, {}).text == item.text
    assert again.fingerprint == item.fingerprint


def test_several_models_by_their_names():
    item = read(models=["/lib/socket.step", "/lib/chip.stp", THEIRS])
    uploads = {"chip.step": step(1), "socket.step": step(2)}
    assert models(with_models(item, uploads)) == (
        [f"{HERE}socket.step", f"{HERE}chip.step", THEIRS],
        uploads,
    )


def test_models_that_come_with_kicad_need_no_file():
    assert models(with_models(read(models=[THEIRS]), {})) == ([THEIRS], {})


@pytest.mark.parametrize(
    ("paths", "uploads", "problem"),
    [
        (["C:/a.step"], {}, "uses the 3D model a.step. Upload it"),
        ([f"{HERE}a.step"], {}, "uses the 3D model a.step"),
        (["C:/a.wrl"], {"b.step": b"solid"}, "b.step is not a STEP file"),
        (["a.step", "b.step"], {"a.step": step()}, "uses the 3D model b.step"),
        (["a.step"], {"a.step": step(), "c.step": step()}, "does not say where c.step belongs"),
        ([], {"a.step": step(), "c.step": step()}, "does not say where a.step belongs"),
    ],
)
def test_every_model_needs_its_file(paths, uploads, problem):
    with pytest.raises(Invalid, match=problem):
        with_models(read(models=paths), uploads)


def test_very_large_models_are_refused(monkeypatch):
    """A small file could otherwise fill the memory."""
    item = with_models(read(), {"body.step": step()})
    monkeypatch.setattr(embedded, "LARGEST", 100)
    with pytest.raises(Invalid, match="too large"):
        models(item)


@pytest.mark.parametrize("data", ["AAAA", "KLUv/SQF", "%%%", ""])
def test_a_damaged_model(data):
    file = parse(f'(file (name "a.step") (type model) (data |{data}|))')
    with pytest.raises(Invalid, match=r"a.step in this footprint is damaged"):
        embedded.content_of(file)


def test_only_models_and_fonts_stay_in_the_file():
    inner = "".join(
        f'(file (name "{name}") (type {kind}) (data |AAAA|))'
        for name, kind in [("own.ttf", "font"), ("sheet.pdf", "datasheet")]
    )
    item = read(more=f"(embedded_files {inner})")
    assert item.left_out == ("sheet.pdf",)
    text = with_models(item, {"body.step": step()}).text
    assert list(embedded.files_in(footprint_in(parse(text)))) == ["own.ttf", "body.step"]
