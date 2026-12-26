import pytest
from django.db import DatabaseError, transaction

from partstudio.core.errors import Conflict, Denied, Invalid, NeedsConfirmation, Outdated
from partstudio.domain.cad.models import Assignment, CadRevision, ItemVersion, LibraryItem
from partstudio.domain.cad.queries import cad_of, events_of_part, find_items, parts_using
from partstudio.domain.cad.revisions import (
    Choice,
    SameName,
    approved_cad,
    change_library,
    choose_for_part,
    count_parts,
    new_version,
    open_cad,
    remove_from_change,
    rename_change,
    upload_for_part,
    upload_to_change,
)
from partstudio.domain.cad.uploads import File
from partstudio.platform.reviews.inbox import inbox, options
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import approve, discard, send_back, submit, take_back
from tests import cad_files as kicad
from tests import world


def item(name):
    return LibraryItem.objects.get(name=name)


def symbols(*names, pins=("1", "2"), **parts):
    text = kicad.library(*(kicad.symbol(name, pins, **parts) for name in names))
    return File("lib.kicad_sym", text)


def footprint(name="R_0603", pads=("1", "2"), **parts):
    return File(f"{name}.kicad_mod", kicad.footprint(name, pads, **parts))


def waiting(user):
    return [entry.subject for entry in inbox(user).waiting]


def second_part(ada, ben, resistors):
    return world.approved_part(ada, ben, resistors, "Another resistor")


# --- The CAD data of a part ------------------------------------------------


def test_from_the_files_to_the_approved_part(ada, ben, part):
    draft = world.new_cad(ada, part)
    assert (str(draft), draft.state, open_cad(part)) == (f"CAD data of {part}", "draft", draft)
    assert approved_cad(part) is None and item("R").current is None

    approve(ben, sent := submit(ada, draft, draft.version), sent.version)
    valid = approved_cad(part)
    assert (str(valid.symbol), str(valid.footprint)) == ("R", "R_0603")
    assert valid.symbol.current.number == 1
    assert valid.footprint.current.facts["models"][0]["name"] == "R_0603.step"
    assert open_cad(part) is None and cad_of([part.pk]) == {part.pk: valid}
    assert [event.action for event in events_of_part(part).order_by("at")] == [
        "cad_revision.started",
        "cad_revision.files_added",
        "cad_revision.submitted",
        "cad_revision.approved",
    ]
    snapshot = events_of_part(part).get(action="cad_revision.approved").snapshot
    assert (snapshot["symbol"], snapshot["footprint"]) == ("R", "R_0603")
    assert [file["name"] for file in snapshot["files"]] == ["R", "R_0603"]


def test_files_can_come_one_after_the_other(ada, part):
    draft = upload_for_part(ada, part, None, [symbols("R")])
    with pytest.raises(Outdated):
        upload_for_part(ada, part, None, [footprint()])
    draft = upload_for_part(ada, part, draft.version, [footprint()])
    draft = upload_for_part(ada, part, draft.version, [File("body.step", kicad.step())])
    version = draft.versions.get(item__kind="footprint")
    assert version.number == 1 and version.facts["models"][0]["name"] == "body.step"


def test_a_model_needs_a_footprint(ada, part):
    with pytest.raises(Invalid, match="Upload the footprint too"):
        upload_for_part(ada, part, None, [File("body.step", kicad.step())])
    assert not CadRevision.objects.exists()


def test_what_is_in_the_library_is_only_chosen(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    other = second_part(ada, ben, resistors)
    draft = choose_for_part(ada, other, None, Choice(item("R"), item("R_0603"), " 10k "))
    world.approve_it(ada, ben, draft)
    assert approved_cad(other).value == "10k"
    assert not draft.versions.exists()
    assert count_parts([item("R"), item("R_0603")]) == {item("R").pk: 2, item("R_0603").pk: 2}
    assert set(parts_using(item("R"))) == {part, other}


def test_the_same_files_again_are_not_a_new_version(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    draft = world.new_cad(ada, second_part(ada, ben, resistors))
    assert not draft.versions.exists()
    assert str(draft.assignments.get().footprint) == "R_0603"


def test_another_content_with_the_same_name(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    other = second_part(ada, ben, resistors)
    files = [symbols("R", fields={"Description": "New"}), footprint(courtyard=False)]
    with pytest.raises(NeedsConfirmation) as asked:
        upload_for_part(ada, other, None, files)
    assert asked.value.doubts == [
        "The library already has another footprint R_0603. One part uses it.",
        "The library already has another symbol R. One part uses it.",
    ]
    assert asked.value.details["same_names"][1] == {"kind": "symbol", "name": "R", "parts": 1}
    assert not CadRevision.objects.filter(part=other).exists()

    kept = upload_for_part(ada, other, None, files, same_name=SameName.KEEP)
    assert not kept.versions.exists() and str(kept.assignments.get().symbol) == "R"
    new = upload_for_part(ada, other, kept.version, files, same_name=SameName.NEW_VERSION)
    assert [str(version) for version in new.versions.order_by("item__name")] == [
        "R version 2",
        "R_0603 version 2",
    ]
    assert item("R").shown.number == 1  # until somebody approves it


def test_a_new_version_is_valid_for_all_parts(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    other = second_part(ada, ben, resistors)
    better = [symbols("R", fields={"Description": "New"})]
    draft = upload_for_part(ada, other, None, better, same_name=SameName.NEW_VERSION)
    with pytest.raises(Invalid, match="Say what is new"):
        submit(ada, draft, draft.version)
    choice = Choice(item("R"), item("R_0603"), change_reason="Better")
    world.approve_it(ada, ben, choose_for_part(ada, other, draft.version, choice))
    assert approved_cad(part).symbol.current.number == 2
    assert approved_cad(part).symbol.current.facts["description"] == "New"


def test_names_differ_by_more_than_capital_letters(ada, ben, part):
    world.cad_for(ada, ben, part)
    with pytest.raises(Invalid, match="already has R_0603, with other capital letters"):
        upload_for_part(ada, part, None, [footprint("r_0603")])


def test_only_one_change_at_a_time_for_a_symbol(ada, ben, part, resistors):
    world.new_cad(ada, part)
    other = second_part(ada, ben, resistors)
    assert upload_for_part(ada, other, None, [symbols("R")])  # exactly the same: used together
    with pytest.raises(Conflict, match=f"R is already being changed: CAD data of {part}"):
        change_library(ada, "Better", [symbols("R", pins=("1",))])


def test_a_part_waits_for_a_symbol_that_is_not_approved(ada, ben, part, resistors):
    first = world.new_cad(ada, part)
    other = second_part(ada, ben, resistors)
    draft = choose_for_part(ada, other, None, Choice(item("R"), item("R_0603")))
    sent = submit(ada, draft, draft.version)
    assert options(ben, sent).obstacle.startswith("R is not approved yet. Approve “CAD data of")
    assert sent not in waiting(ben)
    world.approve_it(ada, ben, first)
    assert sent in waiting(ben)
    approve(ben, sent, sent.version)
    assert approved_cad(other)


def test_what_is_replaced_in_a_draft_disappears(ada, part):
    draft = world.new_cad(ada, part)
    draft = upload_for_part(ada, part, draft.version, [symbols("Resistor")])
    assert not LibraryItem.objects.filter(name="R").exists()
    draft = choose_for_part(ada, part, draft.version, Choice(None, item("R_0603")))
    assert [version.item.name for version in draft.versions.all()] == ["R_0603"]


def test_a_symbol_that_another_part_needs_stays(ada, ben, part, resistors):
    draft = world.new_cad(ada, part)
    other = second_part(ada, ben, resistors)
    choose_for_part(ada, other, None, Choice(item("R"), None))
    with pytest.raises(Conflict, match=f"R is also chosen for {other}"):
        choose_for_part(ada, part, draft.version, Choice(None, None))


def test_what_is_missing(ada, ben, part):
    draft = upload_for_part(ada, part, None, [footprint()])
    with pytest.raises(Invalid, match="Upload a symbol"):
        submit(ada, draft, draft.version)
    draft = upload_for_part(ada, part, draft.version, [symbols("R", pins=("1", "2", "3"))])
    with pytest.raises(Invalid, match=r"The footprint has no pad for pin 3\."):
        submit(ada, draft, draft.version)


def test_a_part_may_have_no_footprint(ada, ben, part):
    world.approve_it(ada, ben, upload_for_part(ada, part, None, [symbols("Heatsink")]))
    assert approved_cad(part).footprint is None


def test_nothing_new(ada, ben, part):
    world.cad_for(ada, ben, part)
    choice = Choice(item("R"), item("R_0603"))
    draft = choose_for_part(ada, part, None, choice)
    with pytest.raises(Invalid, match="Nothing was changed"):
        submit(ada, draft, draft.version)


def test_only_items_of_the_library_can_be_chosen(ada, ben, part):
    draft = world.new_cad(ada, part)
    symbol, drawn = item("R"), item("R_0603")
    with pytest.raises(Invalid, match="not in the library"):
        choose_for_part(ada, part, draft.version, Choice(drawn, symbol))
    discard(ada, draft, draft.version, text="Wrong part")
    with pytest.raises(Invalid, match="not in the library"):
        choose_for_part(ada, part, None, Choice(symbol, None))
    assert not find_items()
    again = world.new_cad(ada, part)
    assert [version.number for version in again.versions.all()] == [2, 2]


def test_who_may_do_it(ada, ben, viewer, part):
    with pytest.raises(Denied):
        world.new_cad(ben, part)
    draft = world.new_cad(ada, part)
    sent = submit(ada, draft, draft.version)
    for person in (ada, viewer):
        with pytest.raises(Denied):
            approve(person, sent, sent.version)
    with pytest.raises(Conflict, match="Take it back"):
        upload_for_part(ada, part, sent.version, [symbols("X")])


# --- Together with a new part ----------------------------------------------


def test_the_cad_data_of_a_new_part_goes_along_with_it(ada, ben, draft_part):
    cad = world.new_cad(ada, draft_part)
    first = draft_part.shown
    assert options(ada, cad).decided_with == first and not options(ada, cad).send
    with pytest.raises(Conflict, match="together with"):
        submit(ada, cad, None)

    sent = submit(ada, first, first.version)
    cad.refresh_from_db()
    assert cad.state == State.IN_REVIEW
    assert waiting(ben) == [sent]
    with pytest.raises(Conflict, match="together with"):
        approve(ben, cad, None)
    with pytest.raises(Conflict, match="Take it back"):
        upload_for_part(ada, draft_part, cad.version, [symbols("X")])

    approve(ben, sent, sent.version)
    draft_part.refresh_from_db()
    assert str(approved_cad(draft_part).symbol) == "R" and item("R").current


def test_it_comes_back_with_the_part(ada, ben, draft_part):
    cad = world.new_cad(ada, draft_part)
    sent = submit(ada, draft_part.shown, None)
    returned = send_back(ben, sent, sent.version, text="Wrong symbol")
    cad.refresh_from_db()
    assert (returned.state, cad.state) == ("draft", "draft")
    sent = submit(ada, returned, returned.version)
    taken = take_back(ada, sent, sent.version)
    cad.refresh_from_db()
    assert (taken.state, cad.state) == ("draft", "draft")
    discard(ada, taken, taken.version, text="Not needed")
    cad.refresh_from_db()
    assert cad.state == State.DISCARDED


def test_a_new_part_with_incomplete_cad_data_is_not_sent(ada, draft_part):
    upload_for_part(ada, draft_part, None, [footprint()])
    with pytest.raises(Invalid, match="Upload a symbol"):
        submit(ada, draft_part.shown, None)
    draft_part.shown.refresh_from_db()
    assert draft_part.shown.state == State.DRAFT


def test_it_can_be_given_up_alone(ada, ben, draft_part):
    cad = world.new_cad(ada, draft_part)
    assert options(ada, cad).discard
    discard(ada, cad, cad.version, text="Later")
    world.approve_it(ada, ben, draft_part.shown)
    draft_part.refresh_from_db()
    assert draft_part.current and approved_cad(draft_part) is None


def test_whoever_approves_the_part_needs_the_right_for_its_cad_data(ada, make_user, draft_part):
    only_parts = make_user("carl", "part.view", "part.approve")
    drew_it = make_user("dora", "part.view", "part.approve", "cad.edit", "cad.approve")
    world.new_cad(drew_it, draft_part)
    sent = submit(ada, draft_part.shown, None)
    for person, reason in (
        (only_parts, f"You may not approve CAD data of {draft_part}."),
        (drew_it, f"You worked on CAD data of {draft_part}, so someone else must approve it."),
    ):
        assert options(person, sent).obstacle == reason
        assert sent not in waiting(person)
        with pytest.raises(Denied):
            approve(person, sent, sent.version)


def test_no_cad_data_while_the_part_waits(ada, draft_part):
    submit(ada, draft_part.shown, None)
    with pytest.raises(Conflict, match="waiting for its approval"):
        world.new_cad(ada, draft_part)


# --- The library -----------------------------------------------------------


def test_bringing_in_an_existing_library(ada, ben):
    files = [symbols("A", "B"), footprint("X"), footprint("Y")]
    change = change_library(ada, "Our present library", files)
    assert (str(change), change.versions.count()) == ("Our present library", 4)
    change = upload_to_change(ada, change, change.version, [footprint("Z")])
    change = remove_from_change(ada, change.versions.get(item__name="Y"))
    change = rename_change(ada, change, change.version, "The first library")
    assert not LibraryItem.objects.filter(name="Y").exists()
    world.approve_it(ada, ben, change)
    assert [found.name for found in find_items()] == ["A", "B", "X", "Z"]
    assert [found.name for found in find_items(kind="footprint")] == ["X", "Z"]
    assert all(found.current_id for found in find_items(unused=True))


def test_a_change_needs_a_content_and_a_reason(ada, ben):
    with pytest.raises(Invalid, match="Say what is new"):
        change_library(ada, " ", [symbols("A")])
    with pytest.raises(Invalid, match="Upload a symbol or a footprint"):
        change_library(ada, "New", [])
    with pytest.raises(Invalid, match="Upload the footprint too"):
        change_library(ada, "New", [File("a.step", kicad.step())])
    world.approve_it(ada, ben, change_library(ada, "New", [symbols("A")]))
    with pytest.raises(Invalid, match="already has exactly this: A"):
        change_library(ada, "New", [symbols("A")])
    assert CadRevision.objects.count() == 1


def test_a_new_version_from_the_page_of_a_footprint(ada, ben, part):
    world.cad_for(ada, ben, part)
    drawn = item("R_0603")
    with pytest.raises(Invalid, match="do not have the footprint R_0603"):
        new_version(ada, drawn, "Better", [footprint("R_0805")])
    change = new_version(ada, drawn, "Better model", [File("better.step", kicad.step(1.5))])
    assert change.versions.get().facts["models"][0]["name"] == "better.step"
    world.approve_it(ada, ben, change)
    drawn.refresh_from_db()
    assert (drawn.current.number, str(drawn.current.revision)) == (2, "Better model")


def test_a_new_version_must_fit_all_parts_that_use_it(ada, ben, part, resistors):
    world.cad_for(ada, ben, part)
    other = second_part(ada, ben, resistors)
    world.cad_for(ada, ben, other, world.cad_files("R", "R_0805"))
    change = new_version(ada, item("R"), "Third pin", [symbols("R", pins=("1", "2", "3"))])
    with pytest.raises(Invalid) as refused:
        submit(ada, change, change.version)
    assert sorted(refused.value.rows) == [
        "R with R_0603: The footprint has no pad for pin 3.",
        "R with R_0805: The footprint has no pad for pin 3.",
    ]


def test_search(ada, ben):
    described = {"Description": "Dual amplifier", "ki_keywords": "opamp rail"}
    files = [symbols("LM358", fields=described), footprint("SOIC-8")]
    change_library(ada, "New", files)
    for query in ("lm3", "dual opamp", "AMPLIFIER lm358", ""):
        assert item("LM358") in find_items(query=query)
    assert not find_items(query="dual regulator")


def test_a_search_begins_with_the_name_itself(ada):
    change_library(ada, "New", [symbols("AR", "FR", "R", "R_Small")])
    assert [found.name for found in find_items(query="r")] == ["R", "R_Small", "AR", "FR"]


# --- What the database refuses ---------------------------------------------


def test_what_was_decided_cannot_be_changed(ada, ben, part):
    revision = world.cad_for(ada, ben, part)
    symbol = item("R")
    changes = [
        lambda: CadRevision.objects.filter(pk=revision.pk).update(change_reason="Other"),
        lambda: CadRevision.objects.filter(pk=revision.pk).delete(),
        lambda: ItemVersion.objects.update(file_name="other"),
        lambda: ItemVersion.objects.all()._raw_delete("default"),
        lambda: Assignment.objects.update(value="1"),
        lambda: LibraryItem.objects.filter(pk=symbol.pk).update(name="Other"),
        lambda: LibraryItem.objects.filter(pk=symbol.pk)._raw_delete("default"),
    ]
    for change in changes:
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
