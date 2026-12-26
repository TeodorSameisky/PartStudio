"""What EDA tools get to see of the parts."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from partstudio.domain.cad.catalogue import entries, find_offered, offered
from partstudio.domain.cad.models import LibraryItem
from partstudio.domain.cad.revisions import Choice, choose_for_part
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.categories import create_category
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.parts.revisions import stop_using
from tests import world


def shown():
    return entries(offered().order_by("kpn_order"))


def choose(ada, ben, part, value="", footprint="R_0603"):
    symbol = LibraryItem.objects.get(name="R")
    pads = LibraryItem.objects.filter(name=footprint).first()
    revision = choose_for_part(ada, part, None, Choice(symbol, pads, value))
    return world.approve_it(ada, ben, revision)


def test_a_part_is_offered_once_everything_is_approved(ada, ben, resistors):
    part = world.new_part(ada, resistors, "Resistor 10k")
    world.new_cad(ada, part)
    assert shown() == []
    world.approve_it(ada, ben, part.shown)
    [entry] = shown()
    assert entry.part == part
    assert (entry.symbol.item.name, entry.footprint.item.name) == ("R", "R_0603")
    assert (entry.value, entry.description) == ("Resistor 10k", "Resistor 10k")


def test_a_part_without_a_symbol_is_not_offered(part):
    assert shown() == []


def test_a_change_counts_when_it_is_approved(ada, ben, part):
    world.cad_for(ada, ben, part)
    revision = world.new_cad(ada, part, world.cad_files("R2", "R_0805"))
    assert [entry.symbol.item.name for entry in shown()] == ["R"]
    smaller = Choice(*(LibraryItem.objects.get(name=name) for name in ("R2", "R_0805")), "", "New")
    world.approve_it(ada, ben, choose_for_part(ada, part, revision.version, smaller))
    assert [entry.symbol.item.name for entry in shown()] == ["R2"]


def test_the_value_is_the_first_parameter_or_a_text_of_its_own(ada, ben, boss, resistors):
    ohms = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω", position=1)
    size = save_parameter(boss, resistors, name="Size", kind="text", position=2)
    first = world.approved_part(ada, ben, resistors, "Resistor", {ohms.pk: "10k", size.pk: "0603"})
    world.cad_for(ada, ben, first)
    second = world.approved_part(ada, ben, resistors, "Resistor", {size.pk: "0805"})
    choose(ada, ben, second)
    third = world.approved_part(ada, ben, resistors, "Resistor", {ohms.pk: "1k"})
    choose(ada, ben, third, "1k0", footprint="")
    assert [entry.value for entry in shown()] == ["10 kΩ", "Resistor", "1k0"]
    assert [entry.footprint is None for entry in shown()] == [False, False, True]
    assert shown()[0].parameters == [("Resistance", "10 kΩ"), ("Size", "0603")]
    assert shown()[1].parameters == [("Size", "0805")]


def test_only_approved_mpns_help_to_find_it(ada, ben, part):
    world.cad_for(ada, ben, part)
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "CRCW0603"))
    propose_mpn(ada, part, world.approved_mpn(ada, ben, "RC0603", "Yageo"))
    assert [entry.mpns for entry in shown()] == [["CRCW0603"]]


def test_a_part_that_should_not_be_used_says_so(ada, ben, boss, part, resistors):
    world.cad_for(ada, ben, part)
    other = world.approved_part(ada, ben, resistors, "Better resistor")
    stop_using(ada, part, reason="Too old", replaced_by=other.kpn)
    [entry] = shown()
    assert entry.description == f"Do not use, replaced by {other}. Resistor"


@pytest.mark.parametrize("more", [1, 3])
def test_the_number_of_queries_does_not_grow(ada, ben, boss, resistors, more):
    ohms = save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω")
    first = world.approved_part(ada, ben, resistors, "Resistor", {ohms.pk: "1k"})
    world.cad_for(ada, ben, first)
    for number in range(more):
        part = world.approved_part(ada, ben, resistors, f"No {number}", {ohms.pk: "2k"})
        choose(ada, ben, part)
        world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, f"MPN{number}"))
    with CaptureQueriesContext(connection) as queries:
        assert len(shown()) == more + 1
    assert len(queries) <= 7


def test_finding_what_a_design_can_use(ada, ben, boss, resistors):
    capacitors = create_category(boss, code="1101", name="Capacitors")

    def ready(category, description, mpn, symbol):
        part = world.approved_part(ada, ben, category, description)
        world.cad_for(ada, ben, part, world.cad_files(symbol, f"{symbol}_0603"))
        world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, mpn))
        return part

    small = ready(resistors, "Resistor 10k 0603", "CRCW-0603/10K", "R")
    ready(resistors, "Resistor 10k 0805", "CRCW0805", "R2")
    ready(capacitors, "Capacitor 10n 0603", "GRM188", "C")
    propose_mpn(ada, small, world.approved_mpn(ada, ben, "NEW-1"))

    def found(query, category=""):
        return [part.kpn for part in find_offered(query, category)]

    assert found("") == ["1101-001", "1102-001", "1102-002"]
    assert found("0603 10k") == ["1102-001"]  # every word, in any order
    assert found("crcw0603") == ["1102-001"]  # an MPN without its marks
    assert found("grm 0603") == ["1101-001"]
    assert found("new-1") == []  # not approved for the part yet
    assert found("0603", "1102") == ["1102-001"]
    stop_using(ada, small, reason="Too old")
    assert found("0603 10k") == []
