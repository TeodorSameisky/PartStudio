"""Parts in review, as people can try them in a design before somebody decides."""

import pytest

from partstudio.core.errors import Missing
from partstudio.domain.cad.catalogue import entries, offered
from partstudio.domain.cad.models import LibraryItem
from partstudio.domain.cad.revisions import Choice, change_library, choose_for_part
from partstudio.domain.cad.trials import entry_of, trials
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.revisions import stop_using
from partstudio.platform.reviews.steps import discard
from tests import world


@pytest.fixture
def ohms(boss, resistors):
    return world.parameter(boss, resistors, "Resistance", "Ω").pk


def tried(*subjects):
    """The parts that show what is reviewed, with the versions that they would have."""
    found = trials(subjects)
    return [
        (one.part.kpn, *map(str, (entry.symbol, entry.footprint)))
        for subject in subjects
        for one in found.get(subject.pk, [])
        for entry in [entry_of(one)]
    ]


def the_only(subject):
    [trial] = trials([subject])[subject.pk]
    return entry_of(trial)


def test_a_new_part_brings_its_cad_data_along(ada, resistors, ohms):
    part = world.new_part(ada, resistors, "Resistor 10k", {ohms: "10k"})
    assert tried(part.shown) == []  # nothing to place without a symbol
    world.new_cad(ada, part)
    assert tried(part.shown) == [("1102-001", "R version 1", "R_0603 version 1")]
    entry = the_only(part.shown)
    assert (entry.value, entry.description) == ("10 kΩ", "Resistor 10k")


def test_a_new_revision_says_what_it_would_change(ada, ben, resistors, ohms):
    part = world.approved_part(ada, ben, resistors, "Resistor 10k", {ohms: "10k"})
    world.cad_for(ada, ben, part)
    revision = world.change(ada, part, description="Resistor 12k", values={ohms: "12k"})
    # What somebody else changes at the same time is another review.
    world.new_cad(ada, part, world.cad_files("R2", "R_0805"))
    assert tried(revision) == [("1102-001", "R version 1", "R_0603 version 1")]
    entry = the_only(revision)
    assert (entry.value, entry.description) == ("12 kΩ", "Resistor 12k")
    assert entry.parameters == [("Resistance", "12 kΩ")]
    [approved] = entries(offered())
    assert (approved.value, approved.description) == ("10 kΩ", "Resistor 10k")


def test_a_new_revision_gets_the_versions_of_today(ada, ben, part):
    world.cad_for(ada, ben, part)
    world.approve_it(ada, ben, world.next_footprint(ada))
    revision = world.change(ada, part, description="Better resistor")
    assert tried(revision) == [("1102-001", "R version 1", "R_0603 version 2")]


def test_new_cad_data_of_a_part(ada, ben, part):
    world.cad_for(ada, ben, part)
    revision = world.new_cad(ada, part, world.cad_files("R", "R_0805"))
    assert tried(revision) == [("1102-001", "R version 1", "R_0805 version 1")]
    assert the_only(revision).description == "Resistor"


def test_a_part_that_only_needs_a_symbol(ada, part):
    revision = world.new_cad(ada, part, world.cad_files()[:1])
    assert tried(revision) == [("1102-001", "R version 1", "None")]


def test_a_new_version_for_all_is_tried_with_a_part_that_uses_it(ada, ben, resistors):
    first, second, third = (
        world.approved_part(ada, ben, resistors, name) for name in ("Old", "Small", "Large")
    )
    world.cad_for(ada, ben, first)
    symbol, footprint = (LibraryItem.objects.get(name=name) for name in ("R", "R_0603"))
    chosen = choose_for_part(ada, second, None, Choice(symbol, footprint))
    world.approve_it(ada, ben, chosen)
    world.cad_for(ada, ben, third, world.cad_files("R", "R_0805"))
    change = world.next_footprint(ada)
    assert tried(change) == [("1102-001", "R version 1", "R_0603 version 2")]
    stop_using(ada, first, reason="Too old")
    assert tried(change) == [("1102-002", "R version 1", "R_0603 version 2")]


def test_as_few_parts_as_possible_show_everything_new(ada, ben, resistors):
    names = [("R", "R_0402"), ("R", "R_0603"), ("C", "C_0603"), ("C", "R_0402")]
    for symbol, footprint in names:
        part = world.approved_part(ada, ben, resistors, f"{symbol} {footprint}")
        world.cad_for(ada, ben, part, world.cad_files(symbol, footprint))
    files = [
        *world.cad_files("R", "R_0603", ("1", "2", "3")),
        *world.cad_files("X", "C_0603", ("1", "2", "3")),
    ]
    change = change_library(ada, "One more pin", files, same_name="new_version")
    assert tried(change) == [
        ("1102-002", "R version 2", "R_0603 version 2"),
        ("1102-003", "C version 1", "C_0603 version 2"),
    ]


def test_every_review_shows_its_own_change(ada, ben, part):
    """Two changes of the library at once, and the same part shows both."""
    world.cad_for(ada, ben, part)
    footprint = world.next_footprint(ada)
    [symbol, *_] = world.cad_files("R", pins=("1", "2", "3"))
    symbol = change_library(ada, "One more pin", [symbol], same_name="new_version")
    assert tried(footprint, symbol) == [
        ("1102-001", "R version 1", "R_0603 version 2"),
        ("1102-001", "R version 2", "R_0603 version 1"),
    ]


def test_what_nobody_can_place(ada, ben, part):
    unused = change_library(ada, "For later", world.cad_files("X", "X_1"))
    mpn = world.approved_mpn(ada, ben)
    use = propose_mpn(ada, part, mpn)
    assert trials([unused, mpn, use, part.shown]) == {}


def test_a_symbol_that_was_given_up(ada, resistors):
    first, second = (world.new_part(ada, resistors, name) for name in ("First", "Second"))
    brought = world.new_cad(ada, first)
    symbol = LibraryItem.objects.get(name="R")
    choose_for_part(ada, second, None, Choice(symbol, None))
    discard(ada, brought, brought.version, text="Not needed")
    [trial] = trials([second.shown])[second.shown.pk]
    with pytest.raises(Missing, match="R is not in the library"):
        entry_of(trial)
