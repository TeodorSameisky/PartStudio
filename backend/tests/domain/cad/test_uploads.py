import io

import pytest

from partstudio.core.errors import Invalid, NeedsConfirmation
from partstudio.domain.cad import uploads
from partstudio.domain.cad.checks import check_pair
from partstudio.domain.cad.uploads import File, check_name, load, read_files
from tests.cad_files import derived, footprint, library, step, symbol


def names(upload):
    return [(item.kind, item.name) for item in upload.items]


def models(upload):
    return {item.name: [m["name"] for m in item.facts["models"]] for item in upload.items}


def test_files_are_sorted_by_what_they_are():
    upload = read_files(
        [
            File("body.STEP", step()),
            File("R_0603 (1).kicad_mod", footprint("R_0603")),
            File("lib.kicad_sym", library(symbol("R"))),
        ],
        single=True,
    )
    assert names(upload) == [("symbol", "R"), ("footprint", "R_0603")] and not upload.models
    (model,) = upload.items[1].facts["models"]
    assert model["name"] == "body.STEP" and model["inside"] and not model["with_kicad"]


def test_what_belongs_to_a_part_is_left_out():
    text = library(symbol("R", fields={"MPN": "RC0603", "Supplier": "X", "Description": "R"}))
    (found,) = read_files([File("lib.kicad_sym", text)]).items
    assert found.facts["left_out"] == ["MPN", "Supplier"] and b"RC0603" not in found.content
    assert "MPN, Supplier" in check_pair(found.facts, None).notes[0]


def test_the_memory_has_a_limit(monkeypatch):
    monkeypatch.setattr(uploads, "LARGEST", 0)
    with pytest.raises(Invalid, match="at most 0 MB"):
        load([("a.step", io.BytesIO(step()))])


def test_a_part_gets_one_symbol_of_a_library():
    file = File("lib.kicad_sym", library(symbol("B10"), symbol("B2"), derived("A", "B2")))
    with pytest.raises(NeedsConfirmation, match="Which one") as asked:
        read_files([file], single=True)
    assert asked.value.details == {"symbols": ["A", "B2", "B10"]}
    assert names(read_files([file], single=True, symbol="A")) == [("symbol", "A")]
    with pytest.raises(Invalid, match=r"no symbol C in lib\.kicad_sym"):
        read_files([file], single=True, symbol="C")


def test_a_library_brings_everything_it_has():
    files = [
        File("lib.kicad_sym", library(symbol("A"), symbol("B"))),
        File("X.kicad_mod", footprint("X", models=["C:/3D/body x.step"])),
        File("Y.kicad_mod", footprint("Y")),
        File("Z.kicad_mod", footprint("Z")),
        File("Body X.stp", step(1)),
        File("Y.step", step(2)),
    ]
    upload = read_files(files)
    assert [name for _, name in names(upload)] == ["A", "B", "X", "Y", "Z"]
    drawn = models(upload_of := read_files(files[1:]))
    assert drawn == {"X": ["Body X.stp"], "Y": ["Y.step"], "Z": []} and not upload_of.models


def test_a_model_alone_waits_for_its_footprint():
    assert read_files([File("a.step", step())]).models == {"a.step": step()}


@pytest.mark.parametrize(
    ("files", "problem"),
    [
        ([("a.pdf", b"")], "no symbol"),
        ([("a.wrl", b"")], "have to be STEP"),
        ([("a.zip", b"")], "Unpack it"),
        ([("a.lib", b"")], "old version of KiCad"),
        ([("a.kicad_sym", library())], r"no symbol in a\.kicad_sym"),
        ([("CON.kicad_mod", footprint())], "Windows"),
        ([("a.kicad_sym", library(symbol("A"))), ("b.kicad_sym", library(symbol("A")))], "more"),
    ],
)
def test_what_cannot_be_used(files, problem):
    with pytest.raises(Invalid, match=problem):
        read_files([File(*file) for file in files])


def test_a_part_has_only_one_footprint():
    files = [File(f"{name}.kicad_mod", footprint(name)) for name in "AB"]
    with pytest.raises(Invalid, match="only one footprint"):
        read_files(files, single=True)


def test_all_problems_are_told_at_once():
    files = [
        File("A.kicad_mod", footprint("A", models=["C:/gone.step"])),
        File("B.kicad_mod", b"nothing"),
        File("C.kicad_mod", footprint("C")),
        File("spare.step", step()),
    ]
    with pytest.raises(Invalid) as refused:
        read_files(files)
    assert [row.split(":")[0] for row in refused.value.rows] == [
        "A.kicad_mod",
        "B.kicad_mod",
        "spare.step",
    ]


def test_nobody_has_to_review_thousands_at_once(monkeypatch):
    monkeypatch.setattr(uploads, "MOST", 2)
    file = File("lib.kicad_sym", library(symbol("A"), symbol("B"), symbol("C")))
    with pytest.raises(Invalid, match=r"There are 3 symbols and footprints .* at most 2"):
        read_files([file])
    assert names(read_files([file], single=True, symbol="B")) == [("symbol", "B")]


@pytest.mark.parametrize("name", ["R_0603", "LM358 (SO-8)", "π-Filter", "QFN-32-1EP_5x5mm", "Ω"])
def test_names(name):
    assert check_name(name) == ""


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("", "empty"),
        (" R", "space"),
        ("R.", "dot"),
        ("A/B", "“/”"),
        ("A{slash}B", "“/”"),
        ("A{x}", "“{”"),
        ("A:B", "“:”"),
        ("50%", "“%”"),
        ("a\nb", "invisible"),
        ("nul", "Windows"),
        ("COM1.v2", "Windows"),
        ("x" * 101, "100"),
    ],
)
def test_names_that_would_make_trouble(name, problem):
    assert problem in check_name(name)
