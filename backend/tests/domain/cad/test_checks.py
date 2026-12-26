from partstudio.domain.cad.checks import check_pair
from partstudio.domain.cad.kicad.footprints import footprint_facts
from partstudio.domain.cad.kicad.symbols import symbol_facts
from tests.cad_files import footprint, pin, symbol


def of_symbol(*pins, **parts):
    return symbol_facts(symbol("U", pins, **parts))


def of_footprint(*pads, **parts):
    return footprint_facts(footprint("SO", pads, **parts).decode())


def test_pins_and_pads_fit():
    found = check_pair(of_symbol("1", "2"), of_footprint("1", "2"))
    assert (found.errors, found.notes) == ((), ())


def test_a_pin_without_a_pad():
    assert check_pair(of_symbol("1", "2", "3"), of_footprint("1", "2")).errors == (
        "The footprint has no pad for pin 3.",
    )
    many = [str(number) for number in range(1, 13)]
    assert check_pair(of_symbol(*many), of_footprint("1", "2")).errors == (
        "The footprint has no pad for the pins 3, 4, 5, 6, 7, 8, 9, 10 and 2 more.",
    )


def test_a_pad_without_a_pin_may_be_right():
    found = check_pair(of_symbol("1"), of_footprint("1", "EP", "MP"))
    assert not found.errors
    assert found.notes == ("The symbol has no pin for the pads EP, MP.",)


def test_a_pin_needs_a_number():
    found = check_pair(of_symbol(pin("", "VCC"), "1"), None)
    assert found.errors == ("The symbol has a pin without a number: VCC.",)


def test_pins_with_a_map_to_other_pads():
    more = (
        '(pin_maps (pin_map "m" (entry "1" "[A,B]")))'
        ' (associated_footprints (footprint "SO" (map "m")))'
    )
    facts = of_symbol("1", "2", more=more)
    pads = of_footprint("A", "B", "2")
    assert check_pair(facts, pads, "SO").errors == () and check_pair(facts, pads, "SO").notes == ()
    assert check_pair(facts, pads, "Other").errors == ("The footprint has no pad for pin 1.",)
    # The message names the pin, because that is what the author has to look at.
    for wrong in ("9", ""):
        facts = of_symbol("1", "2", more=more.replace("[A,B]", wrong))
        assert check_pair(facts, pads, "SO").errors == ("The footprint has no pad for pin 1.",)


def test_a_supply_symbol_needs_no_pad():
    assert check_pair(of_symbol("1", more="(power global)"), of_footprint("5")).errors == ()
