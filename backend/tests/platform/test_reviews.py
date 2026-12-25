"""The approval workflow, shown with parts and MPNs. It is the same for every kind."""

import pytest
from django.db import DatabaseError, transaction

from partstudio.core.errors import Conflict, Denied, Invalid, Missing, Outdated
from partstudio.domain.manufacturers.mpns import MpnDetails, update_mpn
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.models import PartRevision
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.files.models import StoredFile
from partstudio.platform.identity.models import User
from partstudio.platform.reviews.inbox import (
    comment_counts,
    conversation,
    count_waiting,
    inbox,
    last_move,
    options,
    pending,
)
from partstudio.platform.reviews.models import Entry, EntryImage, ReviewRequest, State
from partstudio.platform.reviews.steps import (
    approve,
    ask,
    candidates,
    comment,
    discard,
    may_ask,
    read_images,
    restore,
    revoke,
    send_back,
    submit,
    take_back,
    unask,
)
from partstudio.platform.reviews.workflow import workflow_named, workflow_of
from tests import world
from tests.platform.test_pictures import drawing


@pytest.fixture
def eve(make_user):
    """May look at parts and comment."""
    return make_user("eve", "part.view")


@pytest.fixture
def draft(draft_part):
    return draft_part.shown


@pytest.fixture
def in_review(ada, draft):
    return submit(ada, draft, draft.version)


def waiting(person):
    return [item.subject for item in inbox(person).waiting]


def for_others(person):
    return [item.subject for item in inbox(person).others]


def said(subject):
    return [entry.text or entry.step for entry in conversation(subject)]


# --- Steps -----------------------------------------------------------------


def test_a_review_from_start_to_decision(ada, ben, eve, draft):
    revision = submit(ada, draft, draft.version, to=eve, text="Is 1% enough?")
    assert waiting(eve) == [revision]
    assert for_others(ben) == [revision] and not waiting(ben)
    ask(ada, revision, ben)
    assert waiting(ben) == [revision] and not for_others(ben)
    assert pending(revision) == [eve, ben]

    comment(eve, revision, "Yes.")  # all that eve can do, so it is done
    assert not waiting(eve) and pending(revision) == [ben]
    comment(ben, revision, "I will look at it.")
    assert waiting(ben)  # still has to decide
    revision = send_back(ben, revision, revision.version, text="Add a note")
    assert (revision.state, revision.decided_by) == (State.DRAFT, None)
    assert last_move(revision).text == "Add a note"
    assert not waiting(ben)

    revision = submit(ada, revision, revision.version)
    assert last_move(revision).step == "submitted"
    assert waiting(eve) and waiting(ben)  # it is a new version
    revision = approve(ben, revision, revision.version, text="Good")
    assert not waiting(ben) and not waiting(eve)
    assert (revision.decided_by, revision.decision_note) == (ben, "Good")
    assert said(revision) == [
        "Is 1% enough?",
        "asked",
        "asked",
        "Yes.",
        "I will look at it.",
        "Add a note",
        "submitted",
        "Good",
    ]
    assert comment_counts(revision.AUDIT_TYPE, [revision.pk]) == {revision.pk: 5}


def test_nobody_approves_their_own_work(make_user, ada, draft_part, settings):
    mia = make_user("mia", "part.view", "part.draft", "part.submit", "part.approve")
    revision = world.change(mia, draft_part, description="Mine")
    revision = submit(ada, revision, revision.version)
    assert count_waiting(mia) == 0
    for call in (
        lambda: approve(mia, revision, revision.version),
        lambda: send_back(mia, revision, revision.version, text="No"),
    ):
        with pytest.raises(Denied, match="someone else"):
            call()
    assert "someone else" in options(mia, revision).obstacle
    settings.ALLOW_SELF_APPROVAL = True
    assert count_waiting(mia) == 1
    assert approve(mia, revision, revision.version).state == State.APPROVED


def test_every_step_needs_its_privilege(ada, ben, eve, draft):
    for call in (
        lambda: submit(eve, draft, 1),
        lambda: submit(ben, draft, 1),
        lambda: discard(eve, draft, 1, text="x"),
    ):
        with pytest.raises(Denied):
            call()
    revision = submit(ada, draft, 1)
    for call in (
        lambda: approve(ada, revision, revision.version),
        lambda: approve(eve, revision, revision.version),
        lambda: send_back(eve, revision, revision.version, text="x"),
        lambda: take_back(ben, revision, revision.version),
    ):
        with pytest.raises(Denied):
            call()


def test_steps_only_work_in_their_state(ada, ben, draft):
    for call in (
        lambda: approve(ben, draft, 1),
        lambda: send_back(ben, draft, 1, text="x"),
        lambda: take_back(ada, draft, 1),
    ):
        with pytest.raises(Outdated):
            call()
    revision = world.approve_it(ada, ben, draft)
    for call in (
        lambda: submit(ada, revision, revision.version),
        lambda: discard(ada, revision, revision.version, text="x"),
        lambda: approve(ben, revision, revision.version),
    ):
        with pytest.raises(Outdated):
            call()
    with pytest.raises(Conflict, match="cannot be restored"):
        restore(ada, revision, revision.version)
    with pytest.raises(Conflict, match="cannot be taken back"):
        revoke(ben, revision, revision.version, text="x")


def test_decisions_against_something_need_a_reason(ada, ben, draft):
    with pytest.raises(Invalid, match="give it up"):
        discard(ada, draft, 1, text=" ")
    revision = submit(ada, draft, 1)
    with pytest.raises(Invalid, match="what needs to change") as error:
        send_back(ben, revision, revision.version, text=" ")
    assert list(error.value.fields) == ["text"]


def test_taking_back_allows_changes_again(ada, eve, draft_part, in_review):
    with pytest.raises(Denied):
        take_back(eve, in_review, in_review.version)
    take_back(ada, in_review, in_review.version)
    assert world.change(ada, draft_part, description="New").description == "New"


def test_a_failed_request_sends_nothing(ada, draft):
    with pytest.raises(Conflict, match="cannot review"):
        submit(ada, draft, draft.version, to=ada)
    draft.refresh_from_db()
    assert draft.state == "draft" and not Entry.objects.exists()


def test_the_steps_are_in_the_audit_log(ada, ben, in_review):
    approve(ben, in_review, in_review.version, text="Fine")
    event = AuditEvent.objects.latest("at")
    assert (event.action, event.reason) == ("part_revision.approved", "Fine")
    assert event.snapshot["description"] == "Resistor"


# --- People ----------------------------------------------------------------


def test_who_can_be_asked(settings, make_user, ada, ben, eve, nobody, in_review):
    make_user("gone", "part.view", is_active=False)
    chief = make_user("chief", is_superuser=True)
    flow = workflow_of(in_review)
    found = candidates(flow, in_review)
    assert found.approvers == [ben, chief]
    assert eve in found.others and ada not in [*found.approvers, *found.others]  # wrote it
    settings.ALLOW_SELF_APPROVAL = True
    assert ada in candidates(flow, in_review).others
    assert may_ask(ada, flow) and may_ask(ben, flow)
    assert not may_ask(eve, flow) and not may_ask(nobody, flow)


def test_rules_for_asking(ada, ben, eve, in_review):
    with pytest.raises(Denied):
        ask(eve, in_review, ben)
    with pytest.raises(Conflict, match="cannot review"):
        ask(ben, in_review, ada)
    ask(ada, in_review, eve)
    with pytest.raises(Conflict, match="already asked"):
        ask(ada, in_review, eve)
    with pytest.raises(Denied):
        unask(eve, in_review, eve)
    unask(ada, in_review, eve)
    with pytest.raises(Missing):
        unask(ada, in_review, eve)
    assert not ReviewRequest.objects.exists()


def test_losing_access_empties_the_list(ada, eve, in_review):
    ask(ada, in_review, eve)
    eve.assignments.all().delete()
    assert not waiting(User.objects.get(pk=eve.pk))


# --- Inbox -----------------------------------------------------------------


def test_the_number_beside_reviews(make_user, ada, ben, eve, part, resistors):
    chief = make_user("chief", is_superuser=True)
    assert count_waiting(ben) == 0
    revision = world.change(ada, part, description="New")
    submit(ada, revision, revision.version)
    item = world.new_mpn(ada)
    submit(ada, item, item.version, to=chief)
    ready = world.approved_mpn(ada, ben, "B")
    # This one goes along with a draft, so it does not wait on its own.
    propose_mpn(ada, world.new_part(ada, resistors, "Other"), ready)
    for person, count in ((ben, 1), (chief, 2), (eve, 0), (ada, 0)):
        assert count_waiting(person) == count == len(waiting(person))
    assert for_others(ben) == [item]
    # The proposal is part of the work on the new part.
    kinds = [item.workflow.kind for item in inbox(ada).own]
    assert sorted(kinds) == ["mpn", "part_revision", "part_revision"]


def test_who_changed_an_mpn_does_not_approve_it(make_user, ada, ben):
    mia = make_user("mia", "part.view", "source.draft", "source.approve")
    item = world.new_mpn(ada)
    item = update_mpn(mia, item, item.version, MpnDetails("Vishay", "CRCW0603", "Chip"))
    item = submit(ada, item, item.version)
    with pytest.raises(Denied):
        approve(mia, item, item.version)
    assert count_waiting(mia) == 0 and count_waiting(ben) == 1


def test_what_a_person_can_do_now(ada, ben, eve, draft):
    def possible(person, subject):
        found = vars(options(person, subject))
        return {name for name, value in found.items() if value is True}

    assert possible(ada, draft) == {"send", "discard", "comment"}
    assert possible(ben, draft) == possible(eve, draft) == {"comment"}
    revision = submit(ada, draft, 1)
    assert possible(ada, revision) == {"take_back", "discard", "comment", "ask"}
    assert possible(ben, revision) == {"approve", "send_back", "comment", "ask"}
    assert options(ada, revision).obstacle == ""  # only explained to people who approve parts
    revision = approve(ben, revision, revision.version)
    assert possible(ada, revision) == possible(ben, revision) == set()


# --- Conversation ----------------------------------------------------------


def test_comments_are_permanent_and_end_with_the_decision(nobody, ada, ben, in_review):
    entry = comment(ben, in_review, " Which one? ")
    assert entry.text == "Which one?"
    with pytest.raises(Invalid, match="Write a comment"):
        comment(ben, in_review, "  ")
    with pytest.raises(Invalid, match="4000"):
        comment(ben, in_review, "x" * 4001)
    with pytest.raises(Denied):
        comment(nobody, in_review, "Hello")
    for change in (
        lambda: Entry.objects.update(text="x"),
        lambda: Entry.objects.all().delete(),
    ):
        with pytest.raises(DatabaseError, match="cannot be changed"), transaction.atomic():
            change()
    approve(ben, in_review, in_review.version)
    with pytest.raises(Conflict, match="already decided"):
        comment(ada, in_review, "Too late")


def widths(entry):
    return [image.width for image in entry.images.all()]


def test_words_can_have_images(ada, ben, eve, draft):
    images = read_images([drawing((width, 100)) for width in (300, 100, 200)])
    revision = submit(ada, draft, 1, text="See the plot", images=images[:1])
    comment(eve, revision, "", images)  # an image can say enough
    comment(ben, revision, "Thank you")
    with pytest.raises(Invalid, match="what needs to change"):
        send_back(ben, revision, revision.version, text="", images=images)
    revision = send_back(ben, revision, revision.version, text="This one", images=images[1:])
    found = [(entry.step, entry.text, widths(entry)) for entry in conversation(revision)]
    assert found == [
        ("submitted", "See the plot", [300]),
        ("comment", "", [300, 100, 200]),  # in the order in which they were added
        ("comment", "Thank you", []),
        ("returned", "This one", [100, 200]),
    ]
    assert comment_counts(revision.AUDIT_TYPE, [revision.pk]) == {revision.pk: 4}


def test_images_are_as_permanent_as_the_words(ben, in_review):
    comment(ben, in_review, "", read_images([drawing()]))
    for change in (
        lambda: EntryImage.objects.update(position=2),
        lambda: EntryImage.objects.all()._raw_delete("default"),
    ):
        with pytest.raises(DatabaseError, match="cannot be changed"), transaction.atomic():
            change()


def test_unsuitable_images_are_named(db):
    with pytest.raises(Invalid) as error:
        read_images([drawing(), drawing(kind="GIF")])
    assert error.value.fields == {"images": ["Image 2: Choose a JPEG, PNG or WebP picture."]}
    before = StoredFile.objects.count()
    with pytest.raises(Invalid) as error:
        read_images([drawing((width, 10)) for width in range(1, 12)])
    assert error.value.fields == {"images": ["Add at most 10 images."]}
    assert StoredFile.objects.count() == before  # nothing was read


def test_unknown_kinds_are_missing(db):
    with pytest.raises(Missing):
        workflow_named("invoice")
    assert workflow_named("part_revision").model is PartRevision
