from partstudio.domain.cad.comparison import differences
from partstudio.domain.cad.kicad.footprints import footprint_facts, read_footprint, with_models
from partstudio.domain.cad.kicad.symbols import read_library, symbol_facts, take_symbol
from tests.cad_files import footprint, library, pad, pin, step, symbol


def drawn(pins=("1", "2"), **parts):
    content = library(symbol("U", pins, **parts))
    return symbol_facts(take_symbol(read_library(content), "U").text)


def laid_out(pads=("1", "2"), model=None, **parts):
    read = read_footprint("F", footprint("F", pads, **parts))
    return footprint_facts(with_models(read, model or {}).text)


def test_pins():
    old = drawn([pin("1", "IN+"), pin("2", "IN-", "input"), pin("3"), pin("7", "NC")])
    new = drawn([pin("1", "IN+", "input"), pin("2", "OUT", "output"), pin("3", "A"), pin("10")])
    assert differences(old, new) == [
        "New pin: 10.",
        "Removed pin: 7 NC.",
        "Pin 1 was passive and is now input.",
        "Pin 2 was IN- (input) and is now OUT (output).",
        "Pin 3 was without a name and is now A.",
    ]


def test_many_pins():
    old, new = drawn(["1"]), drawn([str(number) for number in range(1, 31)])
    (line,) = differences(old, new)
    assert line.startswith("New pins: 2, 3, 4") and line.endswith("21 and 9 more.")
    renamed = drawn([pin(str(number), "X") for number in range(1, 31)])
    assert len(differences(new, renamed)) == 21
    assert differences(new, renamed)[-1] == "10 more pins are different."


def test_texts_of_a_symbol():
    old = drawn(fields={"Reference": "IC", "Description": ""})
    new = drawn(fields={"Reference": "U", "Description": "Amplifier"})
    assert differences(old, new) == [
        "The reference letter was IC and is now U.",
        "The description is new: Amplifier.",
    ]


def test_only_lines():
    assert differences(drawn(), drawn()) == ["Only the drawing is different."]


def test_pads():
    old, new = laid_out(["1", "2", "3"]), laid_out(["1", "2", "4", "5"])
    assert differences(old, new)[:2] == ["New pads: 4, 5.", "Removed pad: 3."]
    moved = laid_out([pad("1", 0.5), pad("2")])
    assert "Pads have another size, shape or place." in differences(laid_out(), moved)


def test_the_courtyard():
    old, new = laid_out(), laid_out(courtyard=False)
    (line,) = differences(old, new)
    assert line.startswith("The courtyard was ") and line.endswith(" mm and is now empty.")


def test_models():
    without, one = laid_out(), laid_out(model={"a.step": step()})
    assert differences(without, one) == ["It has a 3D model now: a.step."]
    assert differences(one, without) == ["The 3D model was a.step and is now gone."]
    other = laid_out(model={"b.step": step()})
    assert differences(one, other) == ["The 3D model was a.step and is now b.step."]
    larger = laid_out(model={"a.step": step(2)})
    assert differences(one, larger) == ["The 3D model is different, or it stands in another place."]
    assert differences(one, laid_out(model={"a.step": step()})) == [
        "Only the drawing is different."
    ]
