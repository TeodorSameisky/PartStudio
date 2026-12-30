import pytest

from partstudio.core.errors import Invalid
from partstudio.domain.cad.kicad.sexpr import fields_of, parse
from partstudio.domain.cad.kicad.symbols import (
    library_file,
    of_part,
    pin_numbers,
    read_library,
    symbol_facts,
    take_symbol,
    units_of,
    with_footprints_of,
)
from tests.cad_files import derived, field, library, pin, symbol


def take(name, *symbols, **header):
    return take_symbol(read_library(library(*symbols, **header)), name)


def test_a_library_of_kicad_can_be_read_and_written_again():
    taken = take("R", symbol("C", reference="C"), symbol("R"))
    again = take_symbol(read_library(taken.content), "R")
    assert (again.name, again.version, again.fingerprint) == ("R", 20261130, taken.fingerprint)
    assert list(read_library(taken.content).texts) == ["R"]


def test_names_and_texts_with_quotes_and_brackets():
    odd = r"A\"(b)|c\\"
    texts = read_library(library(symbol(odd, fields={"Description": r"a \"b\" (c"}))).texts
    assert list(texts) == ['A"(b)|c\\']
    taken = take('A"(b)|c\\', symbol(odd, fields={"Description": r"a \"b\" (c"}))
    assert symbol_facts(taken.text)["description"] == 'a "b" (c'


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"", "not a symbol library"),
        (b"\xff\xfe\x00", "no file of KiCad"),
        (b"(kicad_sch (version 20260306))", "not a symbol library"),
        (library(symbol("R"))[:-1], "damaged"),
        (library(symbol("R")) + b")", "damaged"),
        (library(symbol("R")) + b"(more)", "damaged"),
        (library(symbol("R"))[:-40], "damaged"),
        (library(symbol("R"), version=20230620, saved_by="7.0"), "old version of KiCad"),
        (library(symbol("R"), saved_by="11.99"), "newer than 11"),
        (library(symbol("R"), saved_by="12.0"), "newer than 11"),
        (library(symbol("R"), version=20991231, saved_by="?"), "newer than 11"),
        (library(symbol("R")).replace(b"(version 20261130)", b"(version x)"), "old version"),
    ],
)
def test_other_files_are_refused(content, problem):
    with pytest.raises(Invalid, match=problem):
        read_library(content)


def test_the_company_decides_how_new_kicad_may_be(settings):
    newer = library(symbol("R"), version=20271111, saved_by="12.0")
    settings.KICAD_VERSION = 12
    assert list(read_library(newer).texts) == ["R"]


def test_many_brackets_in_brackets_are_no_symbol():
    deep = library("(" * 5000 + ")" * 5000)
    with pytest.raises(Invalid, match="not a file of KiCad"):
        read_library(deep)


def test_a_derived_symbol_becomes_complete():
    parent = symbol("LM2904", ["1", "2", "3"], reference="U", units=2)
    child = derived("LM358", "LM2904", {"Description": "Dual amplifier", "ki_keywords": "opamp"})
    taken = take("LM358", parent, child)
    facts = symbol_facts(taken.text)
    assert "extends" not in taken.text and "LM2904" not in taken.text
    assert [unit.node.values[0] for unit in units_of(parse(taken.text))] == [
        "LM358_0_1",
        "LM358_1_1",
        "LM358_2_1",
    ]
    assert (facts["reference"], facts["units"], len(facts["pins"])) == ("U", 2, 6)
    assert (facts["description"], facts["keywords"]) == ("Dual amplifier", "opamp")


def test_a_symbol_derived_from_a_derived_one():
    chain = [symbol("A", reference="U"), derived("B", "A", {"Description": "b"}), derived("C", "B")]
    assert symbol_facts(take("C", *chain).text)["description"] == "b"


@pytest.mark.parametrize(
    ("symbols", "problem"),
    [
        ([derived("B", "A")], "B is derived from A, which is not in this file"),
        ([derived("A", "B"), derived("B", "A")], "derived from itself"),
    ],
)
def test_a_symbol_without_its_parent_is_refused(symbols, problem):
    with pytest.raises(Invalid, match=problem):
        take(parse(symbols[0]).values[0], *symbols)


def test_what_belongs_to_a_part_is_left_out():
    fields = {"Footprint": "Lib:R_0603", "Datasheet": "https://a.example", "MPN": "RC0603"}
    files = '(embedded_files (file (name "a.pdf") (type datasheet) (data |AAAA|)))'
    taken = take("R", symbol("R", fields={**fields, "ki_fp_filters": "R_*"}, more=files))
    assert taken.left_out == ("MPN", "embedded files")
    assert "R_0603" not in taken.text and "example" not in taken.text and "AAAA" not in taken.text
    assert "ki_fp_filters" in taken.text


def test_only_a_real_change_changes_the_fingerprint():
    first = take("R", symbol("R")).fingerprint
    saved_again = symbol("R", fields={"Description": ""}).replace(" (embedded_fonts no)", "")
    saved_again = saved_again.replace("(show_name no) ", "").replace(" (", "\n\t(")
    assert take("R", saved_again, version=20251024, saved_by="10.0").fingerprint == first
    assert take("R", symbol("R", ["1", "3"])).fingerprint != first
    assert take("R", symbol("R", fields={"Description": "Resistor"})).fingerprint != first


def test_facts_about_pins():
    pins = [pin("10", "OUT", "output"), pin("2", "GND", "power_in"), pin("[3-5,A1]", "NC")]
    facts = symbol_facts(symbol("U1", pins, reference="U"))
    assert facts["pins"] == [
        {"number": "2", "name": "GND", "type": "power_in", "unit": 1},
        {"number": "3", "name": "NC", "type": "passive", "unit": 1},
        {"number": "4", "name": "NC", "type": "passive", "unit": 1},
        {"number": "5", "name": "NC", "type": "passive", "unit": 1},
        {"number": "10", "name": "OUT", "type": "output", "unit": 1},
        {"number": "A1", "name": "NC", "type": "passive", "unit": 1},
    ]
    assert not facts["power"] and not facts["exclude_from_sim"]


def test_facts_about_special_symbols():
    assert symbol_facts(symbol("GND", ["1"], more="(power global)"))["power"]
    assert symbol_facts(symbol("Logo", [], simulated=False))["exclude_from_sim"]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("7", ["7"]),
        ("[1-3]", ["1", "2", "3"]),
        ("[A1-A3,B7]", ["A1", "A2", "A3", "B7"]),
        ("[1, 2 ,]", ["1", "2"]),
        ("[A1-B3]", ["[A1-B3]"]),
        ("[3-1]", ["[3-1]"]),
        ("[1-99999999999]", ["[1-99999999999]"]),
        ("[]", ["[]"]),
        (r"[a\,b,c\]]", ["a,b", "c]"]),
    ],
)
def test_one_pin_for_several_pads(text, numbers):
    assert pin_numbers(text) == numbers


def test_pads_with_other_numbers_than_the_pins():
    maps = (
        '(pin_maps (pin_map "SOT" (entry "1" "3") (entry "2" "[1,2]")))'
        ' (associated_footprints (footprint "Mine:SOT-23" (map "SOT")) (footprint "SO-8"))'
    )
    text = symbol("Q", ["1", "2"], more=maps)
    assert symbol_facts(text)["pads"] == {"SOT-23": {"1": ["3"], "2": ["1", "2"]}}
    published = with_footprints_of("PCM_Lib", ["SOT-23"], text)
    assert '(footprint "PCM_Lib:SOT-23" (map "SOT"))' in published
    assert '(footprint "SO-8")' in published


def test_several_symbols_in_one_file():
    texts = [take(name, symbol(name)).text for name in ("A", "B")]
    joined = read_library(library_file(20261130, texts))
    assert list(joined.texts) == ["A", "B"]


def test_a_symbol_with_far_too_many_pins_is_refused():
    pins = [pin(f"[{first}-{first + 9000}]") for first in (1, 10_001)]
    with pytest.raises(Invalid, match="too many pins"):
        symbol_facts(symbol("X", pins))


def test_a_field_may_be_private():
    text = symbol("R").replace(field("Datasheet", ""), '(property private "Cost" "3" (at 0 0 0))')
    assert take("R", text).left_out == ("Cost",)


# --- For one part ----------------------------------------------------------

MAPPED = (
    '(pin_maps (pin_map "SOT" (entry "1" "3") (entry "[2,3]" "[1,2]")))'
    ' (associated_footprints (footprint "Lib:SOT-23" (map "SOT")) (footprint "Lib:SO-8"))'
)


def test_the_symbol_of_a_part_has_all_its_fields():
    fields = {"Value": '10 "k"', "Footprint": "Lib:R_0603", "KPN": "1102-001", "Power": "0.1 W"}
    placed = of_part(take("R", symbol("R", units=2)), "1102-001", fields, "R_0603")
    node = parse(placed.text)
    assert (placed.name, node.values) == ("1102-001", ["1102-001"])
    assert [unit.values[0] for unit in node.all("symbol")] == [
        "1102-001_0_0",
        "1102-001_1_0",
        "1102-001_2_0",
    ]
    texts = {name: item.values[-1] for name, item in fields_of(node).items()}
    assert texts == {"Reference": "R", "Datasheet": "", **fields}
    assert all(fields_of(node)[name].says("hide") for name in ("KPN", "Power"))


@pytest.mark.parametrize("aligned", ["", "(justify left bottom)"])
def test_a_field_that_everybody_should_see_stands_below_the_value(aligned):
    value = f'(property "Value" "R" (at 1.27 -3.81 0) (effects {aligned}))'
    text = symbol("R").replace(field("Value", "R"), value)
    fields = {"KPN": "1102-001", "Approval": "Not approved"}
    shown = of_part(take("R", text), "X", fields, "", visible={"Approval"}).text
    number, mark = (fields_of(parse(shown))[name] for name in fields)
    assert number.says("hide") and not mark.says("hide")
    assert mark.numbers("at") == (1.27, -6.35, 0)
    assert aligned in shown[mark.start : mark.end] and ("justify" in shown) == bool(aligned)


def switches(text, footprint):
    node = parse(of_part(take("R", text), "X", {}, footprint).text)
    names = ("on_board", "in_bom", "exclude_from_sim")
    assert len(list(node.all(*names))) == len(names)
    return [node.says(name) for name in names]


def test_the_symbol_of_a_part_says_where_it_belongs():
    assert switches(symbol("R"), "R_0603") == [True, True, False]
    assert switches(symbol("R"), "") == [False, True, False]


def test_a_part_is_only_left_out_of_simulations_if_its_symbol_says_so():
    """KiCad simulates a resistor without any model, from its value."""
    model = {"Sim.Device": "R"}
    for text in (symbol("R"), symbol("R", fields=model)):
        assert switches(text, "R_0603")[2] is False
    for text in (symbol("R", simulated=False), symbol("R", fields=model, simulated=False)):
        assert switches(text, "R_0603")[2] is True


def test_the_symbol_of_a_part_has_one_body_style_that_stands_for_all():
    """KiCad's panel places a part in no certain style: wires would not follow its pins."""
    other = f'(symbol "Gate_1_2" {pin("1")} {pin("2")}) (symbol "Gate_1_1"'
    gate = symbol("Gate", more="(body_styles demorgan)").replace('(symbol "Gate_1_1"', other)
    node = parse(of_part(take("Gate", gate), "X", {}, "SO-14").text)
    assert [(unit.number, unit.style) for unit in units_of(node)] == [(0, 0), (1, 0)]
    assert len(list(units_of(node)[1].node.all("pin"))) == 2
    assert node.get("body_styles") is None


@pytest.mark.parametrize(
    ("footprint", "numbers"), [("SOT-23", ["3", "[1,2]", "4"]), ("SO-8", ["1", "[2,3]", "4"])]
)
def test_the_pins_of_a_part_have_the_numbers_of_its_pads(footprint, numbers):
    text = of_part(
        take("Q", symbol("Q", ["1", "[2,3]", "4"], more=MAPPED)), "Q1", {}, footprint
    ).text
    [unit] = [item for item in parse(text).all("symbol") if item.values == ["Q1_1_0"]]
    assert [pin.value("number") for pin in unit.all("pin")] == numbers
    # Otherwise KiCad would apply it again if somebody chooses that footprint by hand.
    assert symbol_facts(text)["pads"] == {}
