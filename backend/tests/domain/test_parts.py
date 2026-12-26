from collections.abc import Callable

import pytest
from django.db import DatabaseError, connection, transaction

from partstudio.core.errors import Conflict, Denied, Invalid, Missing, Outdated
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.comparison import compare_part
from partstudio.domain.parts.models import Category, Part, PartRevision
from partstudio.domain.parts.queries import events_of_part, find_parts, number_of_parts
from partstudio.domain.parts.revisions import (
    PartContent,
    change_part,
    open_revision,
    stop_using,
    use_again,
)
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import approve, discard, send_back, submit, take_back
from tests import world


def test_a_part_becomes_approved(ada, ben, draft_part):
    assert draft_part.current is None
    revision = world.approve_it(ada, ben, draft_part.shown)
    draft_part.refresh_from_db()
    assert draft_part.current == draft_part.shown == revision
    assert (revision.state, revision.decided_by) == (State.APPROVED, ben)


def test_approved_content_stays_until_the_next_approval(ada, ben, part):
    first = part.current
    draft = world.change(ada, part, "Tighter tolerance", description="Resistor 1%")
    part.refresh_from_db()
    assert part.current == part.shown == first and first.description == "Resistor"
    world.approve_it(ada, ben, draft)
    part.refresh_from_db()
    assert (part.current.number, part.current.description) == (2, "Resistor 1%")


def test_a_new_revision_exists_only_after_a_change(ada, part):
    """Nothing is stored when somebody only opens the edit page or saves it unchanged."""
    shown = part.shown
    same = PartContent(shown.description, shown.notes)
    with pytest.raises(Invalid, match="Nothing was changed"):
        change_part(ada, part, shown.pk, shown.version, same, reason="Why not")
    with pytest.raises(Invalid, match="needs a new revision") as error:
        change_part(ada, part, shown.pk, shown.version, PartContent("Better"))
    assert list(error.value.fields) == ["reason"]
    assert part.revisions.count() == 1

    changed = change_part(ada, part, shown.pk, shown.version, PartContent("Better"), reason="x")
    assert (changed.number, changed.state, changed.change_reason) == (2, State.DRAFT, "x")
    # The first page is still open somewhere.
    with pytest.raises(Outdated):
        change_part(ada, part, shown.pk, shown.version, PartContent("Other"), reason="y")
    # The reason of the draft can be written better, but not left out.
    with pytest.raises(Invalid):
        change_part(ada, part, changed.pk, changed.version, PartContent("Best"), reason=" ")
    best = change_part(ada, part, changed.pk, changed.version, PartContent("Best"), reason="z")
    assert (best.pk, best.description, best.change_reason) == (changed.pk, "Best", "z")


def test_outdated_actions_are_refused(ada, boss, draft_part):
    seen = draft_part.shown
    world.change(ada, draft_part, description="New")
    for call in (
        lambda: change_part(boss, draft_part, seen.pk, seen.version, PartContent("Mine")),
        lambda: submit(ada, seen, seen.version),
        lambda: discard(ada, seen, seen.version, text="x"),
    ):
        with pytest.raises(Outdated):
            call()
    seen.refresh_from_db()
    assert seen.description == "New"


def test_a_revision_in_review_cannot_be_edited(ada, draft_part):
    revision = submit(ada, draft_part.shown, 1)
    with pytest.raises(Conflict, match="waiting for approval"):
        change_part(ada, draft_part, revision.pk, revision.version, PartContent("x"))


def test_approver_cannot_approve_content_they_did_not_see(ada, ben, draft_part):
    seen = submit(ada, draft_part.shown, 1)
    send_back(ben, seen, seen.version, text="Fix")
    again = world.change(ada, draft_part, description="Other")
    submit(ada, again, again.version)
    with pytest.raises(Outdated):
        approve(ben, seen, seen.version)


def test_a_discarded_part_keeps_its_number_and_can_continue(ada, draft_part):
    with pytest.raises(Invalid, match="why"):
        discard(ada, draft_part.shown, 1, text=" ")
    first = discard(ada, draft_part.shown, 1, text="Not needed")
    again = change_part(
        ada, draft_part, first.pk, first.version, PartContent("Needed"), reason="Needed after all"
    )
    draft_part.refresh_from_db()
    assert again.number == 2 and draft_part.shown == again


@pytest.mark.parametrize(
    "sql", ["UPDATE parts_partrevision SET description = 'x'", "DELETE FROM parts_partrevision"]
)
def test_the_database_protects_approved_revisions(part, sql):
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


def test_there_is_only_one_open_revision(ada, part):
    world.change(ada, part, description="New")
    second = PartRevision(part=part, number=3, description="x", created_by=ada)
    with pytest.raises(DatabaseError), transaction.atomic():
        second.save()
    assert open_revision(part).number == 2


# --- Search ----------------------------------------------------------------


def test_search_finds_numbers_and_descriptions(ada, ben, part):
    for query, found in (("resis", True), ("1102-0", True), ("capacitor", False), ("", True)):
        assert (part in find_parts(query=query)) is found
    draft = world.change(ada, part, description="Better")
    assert part in find_parts(status="approved") and part in find_parts(status="draft")
    submit(ada, draft, draft.version)
    assert part in find_parts(status="in_review") and part not in find_parts(status="draft")
    assert not find_parts(query="better")  # lists show the approved content


def test_every_word_of_a_search_has_to_match(ada, ben, resistors, part):
    other = world.approved_part(ada, ben, resistors, "Resistor 10k 1% 0603")
    proposed = world.approved_mpn(ada, ben, "CRCW0603-10K0", "Vishay")
    propose_mpn(ada, other, proposed)
    for query in ("0603 resistor", "10k 1102", "crcw0603 10k0", "1% RESISTOR"):
        assert list(find_parts(query=query)) == [other], query
    assert not find_parts(query="resistor 47k")
    assert len(find_parts(query="k0")) == 0  # too short for an MPN
    take_back(ada, other.uses.get(), None)
    assert not find_parts(query="crcw0603")


def test_a_discarded_part_only_shows_when_it_is_asked_for(ada, ben, resistors, part):
    gone = world.new_part(ada, resistors, "Resistor by mistake")
    assert gone in find_parts() and gone in find_parts(usable=True)
    discard(ada, gone.shown, 1, text="Not needed")
    gone.refresh_from_db()
    assert gone.is_discarded and not part.is_discarded
    assert list(find_parts()) == list(find_parts(query="resistor")) == [part]
    assert list(find_parts(status="discarded")) == [gone]
    # Its number stays taken, so whoever enters it learns why.
    assert list(find_parts(query=gone.kpn)) == [gone]
    assert not find_parts(query=gone.kpn, usable=True)
    sizes = Category.objects.annotate(size=number_of_parts()).values_list("code", "size")
    assert dict(sizes)["1102"] == 1

    # An approved part is still there when a change of it is discarded.
    draft = world.change(ada, part, description="Better")
    discard(ada, draft, draft.version, text="Not better")
    assert list(find_parts()) == [part]
    same = PartContent(gone.shown.description)
    change_part(ada, gone, gone.shown.pk, gone.shown.version, same, reason="Needed after all")
    assert gone in find_parts() and not find_parts(status="discarded")


# --- Do not use ------------------------------------------------------------


def test_parts_that_should_not_be_used(ada, ben, resistors, part):
    other = world.new_part(ada, resistors, "Stronger")
    with pytest.raises(Invalid, match="not approved yet"):
        stop_using(ada, part, reason="Too weak", replaced_by=other.kpn)
    for wrong, text in ((part.kpn, "itself"), ("9999-999", "no part")):
        with pytest.raises(Invalid, match=text) as error:
            stop_using(ada, part, reason="Too weak", replaced_by=wrong)
        assert list(error.value.fields) == ["replaced_by"]
    with pytest.raises(Invalid, match="Say why"):
        stop_using(ada, part, reason=" ")
    with pytest.raises(Denied):
        stop_using(ben, part, reason="Too weak")
    world.approve_it(ada, ben, other.shown)
    stop_using(ada, part, reason="Too weak", replaced_by=other.kpn)
    part.refresh_from_db()
    assert part.warning == f"Do not use, replaced by {other.kpn}"
    with pytest.raises(Invalid, match="itself marked"):  # so there is never a circle
        stop_using(ada, other, reason="Loop", replaced_by=part.kpn)
    assert list(find_parts(status="do_not_use")) == [part]
    assert list(find_parts(usable=True)) == [other]

    use_again(ada, part, reason="Mistake")
    part.refresh_from_db()
    assert (part.warning, part.replaced_by, part.do_not_use_reason) == ("", None, "")


# --- Comparison and history ------------------------------------------------


def test_comparison_with_the_approved_revision(ada, ben, draft_part):
    first = world.approve_it(ada, ben, draft_part.shown)
    whole = compare_part(first)
    assert whole.base is None and [(one.name, one.after) for one in whole.fields] == [
        ("Category", "1102 Resistors"),
        ("Description", "Resistor"),
        ("Notes", ""),
    ]
    second = world.change(ada, draft_part, notes="70 °C")
    found = compare_part(second)
    assert found.base == first
    changed = [(field.name, field.before, field.after) for field in found.fields if field.changed]
    assert changed == [("Notes", "", "70 °C")]
    # Afterwards it still shows what this revision changed.
    second = world.approve_it(ada, ben, second)
    third = world.change(ada, draft_part, notes="80 °C")
    assert compare_part(second).base == first and compare_part(third).base == second


def told(events) -> list[tuple[str, str, str]]:
    """Oldest first: action, who, why."""
    return [(event.action, event.actor_label, event.reason) for event in events.order_by("at")]


def test_history_tells_what_who_and_why(ada, ben, draft_part):
    revision = submit(ada, draft_part.shown, 1)
    approve(ben, revision, revision.version, text="Checked against the datasheet")
    draft = world.change(ada, draft_part, "Tolerance was missing", description="Resistor 1%")
    draft = world.change(ada, draft_part, "Tolerance was missing", description="Resistor 2%")
    world.approve_it(ada, ben, draft)
    events = events_of_part(draft_part)
    assert told(events) == [
        ("part.created", "ada", ""),
        ("part_revision.submitted", "ada", ""),
        ("part_revision.approved", "ben", "Checked against the datasheet"),
        ("part_revision.started", "ada", "Tolerance was missing"),
        ("part_revision.edited", "ada", ""),
        ("part_revision.submitted", "ada", ""),
        ("part_revision.approved", "ben", ""),
    ]
    # The approval shows the difference to the previously approved revision, and keeps it all.
    approval = events.latest("at")
    assert approval.before == {"description": "Resistor", "revision": 1}
    assert approval.after == {"description": "Resistor 2%", "revision": 2}
    assert approval.snapshot == {"description": "Resistor 2%", "revision": 2, "notes": ""}


def test_histories_do_not_mix(ada, part, resistors):
    other = world.new_part(ada, resistors, "Other")
    assert [event.action for event in events_of_part(other)] == ["part.created"]


def test_nothing_is_stored_when_an_action_fails(ada, resistors):
    """The change and its entry in the audit log belong to one transaction."""
    before = AuditEvent.objects.count()
    calls: list[Callable[[], object]] = [
        lambda: world.new_part(ada, resistors, " "),
        lambda: world.new_part(ada, resistors, "x" * 201),
    ]
    for call in calls:
        with pytest.raises(Invalid):
            call()
    assert AuditEvent.objects.count() == before and not Part.objects.exists()


def test_a_missing_part_is_reported(ada, part):
    ghost = Part(kpn="1102-999", organisation=part.organisation, category=part.category)
    with pytest.raises(Missing):
        stop_using(ada, ghost, reason="x")
