import pytest
from django.db import DatabaseError, connection, transaction

from partstudio.core.errors import Conflict, Denied, Invalid, Outdated
from partstudio.domain.manufacturers.makers import update_manufacturer
from partstudio.domain.manufacturers.models import MpnStatus
from partstudio.domain.manufacturers.mpns import MpnDetails, set_status, update_mpn
from partstudio.domain.parts.avl import (
    approved_mpns,
    listed_uses,
    propose_mpn,
    proposed_mpns,
    uses_decided_with,
)
from partstudio.domain.parts.models import MpnUse
from partstudio.domain.parts.queries import events_of_mpn, events_of_part, suggest_mpns
from partstudio.platform.reviews.inbox import count_waiting, inbox, options
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import (
    approve,
    discard,
    revoke,
    send_back,
    submit,
    take_back,
    why_not_approve,
)
from tests import world


@pytest.fixture
def item(ada, ben):
    return world.approved_mpn(ada, ben)


def waiting(person):
    return [entry.subject for entry in inbox(person).waiting]


# --- An approved part: every MPN is decided on its own ---------------------


def test_an_mpn_is_approved_before_parts_can_use_it(ada, ben, part):
    item = world.new_mpn(ada)
    with pytest.raises(Conflict, match="not approved yet"):
        propose_mpn(ada, part, item)
    item = world.approve_it(ada, ben, item)
    use = propose_mpn(ada, part, item)
    assert waiting(ben) == [use] and proposed_mpns([part.pk]) == {part.pk: [item]}
    with pytest.raises(Denied):
        approve(ada, use, use.version)
    assert approve(ben, use, use.version).state == State.APPROVED
    assert approved_mpns([part.pk]) == {part.pk: [item]}


def test_nobody_approves_their_own_proposal(make_user, part, item, settings):
    mia = make_user("mia", "part.view", "source.draft", "source.approve")
    use = propose_mpn(mia, part, item)
    with pytest.raises(Denied, match="someone else"):
        approve(mia, use, use.version)
    settings.ALLOW_SELF_APPROVAL = True
    assert approve(mia, use, use.version).state == State.APPROVED


def test_an_mpn_can_be_removed_and_proposed_again(ada, ben, part, item):
    use = world.use_mpn(ada, ben, part, item)
    with pytest.raises(Conflict, match="already listed"):
        propose_mpn(ada, part, item)
    with pytest.raises(Invalid, match="why"):
        revoke(ben, use, use.version, text=" ")
    with pytest.raises(Denied):
        revoke(ada, use, use.version, text="Solder problems")
    gone = revoke(ben, use, use.version, text="Solder problems")
    assert gone.state == State.DISCARDED and not listed_uses(part)
    with pytest.raises(Outdated):
        revoke(ben, gone, gone.version, text="Again")
    again = propose_mpn(ada, part, item)
    assert send_back(ben, again, again.version, text="No").state == State.REJECTED
    assert part.uses.count() == 2


def test_a_proposal_can_be_withdrawn_but_not_discarded(ada, part, item):
    use = propose_mpn(ada, part, item)
    with pytest.raises(Conflict, match="cannot be discarded"):
        discard(ada, use, use.version, text="x")
    assert take_back(ada, use, use.version).state == State.DISCARDED


@pytest.mark.parametrize(
    "sql", ["DELETE FROM parts_mpnuse", "UPDATE parts_mpnuse SET state = 'approved'"]
)
def test_the_database_keeps_the_decisions(ada, ben, part, item, sql):
    use = propose_mpn(ada, part, item)
    send_back(ben, use, use.version, text="No")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


def test_a_status_change_reaches_every_part_without_a_revision(ada, ben, resistors, part, item):
    other = world.approved_part(ada, ben, resistors, "Other")
    for used_in in (part, other):
        world.use_mpn(ada, ben, used_in, item)
    set_status(ada, item, status=MpnStatus.OBSOLETE, source="Website")
    found = approved_mpns([part.pk, other.pk])
    assert [mpns[0].status for mpns in found.values()] == ["obsolete", "obsolete"]
    assert part.revisions.count() == other.revisions.count() == 1


# --- A new part is approved together with its MPNs -------------------------


@pytest.fixture
def proposal(ada, draft_part, item):
    return propose_mpn(ada, draft_part, item)


def test_a_part_is_approved_together_with_its_new_mpns(ada, ben, draft_part, proposal):
    revision = draft_part.shown
    with pytest.raises(Conflict, match="together with 1102-001 revision 1"):
        approve(ben, proposal, proposal.version)
    assert waiting(ben) == []
    revision = submit(ada, revision, revision.version)
    assert waiting(ben) == [revision]  # one item, not two
    assert options(ben, proposal).decided_with == revision and not options(ben, proposal).approve
    assert uses_decided_with(revision) == [proposal]
    revision = approve(ben, revision, revision.version)
    proposal.refresh_from_db()
    assert (proposal.state, proposal.decided_by) == (State.APPROVED, ben)
    assert (proposal.decided_with, uses_decided_with(revision)) == (revision, [proposal])


def test_approving_a_part_needs_the_right_for_its_mpns(make_user, ada, ben, draft_part, proposal):
    pat = make_user("pat", "part.view", "part.approve")
    revision = submit(ada, draft_part.shown, 1)
    assert "new MPNs" in why_not_approve(pat, revision)
    with pytest.raises(Denied):
        approve(pat, revision, revision.version)
    assert count_waiting(pat) == 0
    revision = send_back(pat, revision, revision.version, text="Another MPN please")

    mia = make_user("mia", "part.view", "part.approve", "source.draft", "source.approve")
    propose_mpn(mia, draft_part, world.approved_mpn(ada, ben, "RC0603", "Yageo"))
    revision = submit(ada, revision, revision.version)
    assert "You proposed one" in why_not_approve(mia, revision)
    assert count_waiting(mia) == 0 and count_waiting(ben) == 1


def test_a_new_mpn_during_the_review_needs_another_look(ada, ben, draft_part, item):
    revision = submit(ada, draft_part.shown, 1)
    use = propose_mpn(ada, draft_part, item)
    with pytest.raises(Outdated):
        approve(ben, revision, revision.version)
    revision.refresh_from_db()
    seen = revision.version
    take_back(ada, use, use.version)
    with pytest.raises(Outdated):
        approve(ben, revision, seen)


def test_giving_up_a_new_part_gives_up_its_mpns(ada, draft_part, proposal):
    revision = discard(ada, draft_part.shown, 1, text="Not needed")
    proposal.refresh_from_db()
    assert (proposal.state, proposal.decided_with) == (State.DISCARDED, revision)


def test_giving_up_a_change_keeps_the_proposals(ada, part, item):
    use = propose_mpn(ada, part, item)
    draft = world.change(ada, part, description="Other")
    discard(ada, draft, draft.version, text="Not needed")
    use.refresh_from_db()
    assert use.state == State.IN_REVIEW


# --- Suggestions -----------------------------------------------------------


def test_suggestions(ada, ben, part, resistors):
    for number, maker in (("CRCW0603-10K", "Vishay"), ("RC0603", "Yageo"), ("X-RC0603", "Yageo")):
        world.approved_mpn(ada, ben, number, maker, description="Chip resistor")
    propose_mpn(ada, part, world.approved_mpn(ada, ben, "RC0603-USED", "Yageo"))
    world.new_mpn(ada, "RC0603-DRAFT", "Yageo")

    def suggested(text):
        return [item.mpn for item in suggest_mpns(part, text)]

    assert suggested("crcw 0603 10k") == ["CRCW0603-10K"]
    assert suggested("yageo") == ["RC0603", "X-RC0603"]
    assert suggested("chip vishay") == ["CRCW0603-10K"]
    assert suggested("rc0603")[-1] == "X-RC0603"  # those that start with the text come first
    assert suggested(" ") == suggested("--") == suggested("nothing") == []
    other = world.new_part(ada, resistors, "Other")
    assert "RC0603-USED" in [item.mpn for item in suggest_mpns(other, "yageo")]


# --- History ---------------------------------------------------------------


def test_the_history_of_an_mpn_tells_what_who_and_why(ada, ben, part):
    item = world.new_mpn(ada)
    update_mpn(ada, item, 1, MpnDetails("Vishay", "CRCW0603", "Chip"), reason="Was empty")
    set_status(ada, item, status=MpnStatus.ACTIVE, source="vishay.com")
    world.approve_it(ada, ben, item)
    use = propose_mpn(ada, part, item, reason="Second source")
    use = approve(ben, use, use.version, text="Fits")
    revoke(ben, use, use.version, text="Solder problems")
    update_manufacturer(ada, item.manufacturer, name="Vishay Dale", reason="New name")
    events = events_of_mpn(item).order_by("at")
    assert [(event.action, event.actor_label, event.reason) for event in events] == [
        ("mpn.created", "ada", ""),
        ("mpn.changed", "ada", "Was empty"),
        ("mpn.status", "ada", "vishay.com"),
        ("mpn.submitted", "ada", ""),
        ("mpn.approved", "ben", ""),
        ("mpn_use.submitted", "ada", "Second source"),
        ("mpn_use.approved", "ben", "Fits"),
        ("mpn_use.revoked", "ben", "Solder problems"),
        ("manufacturer.changed", "ada", "New name"),
    ]


def test_part_history_has_status_checks_only_while_the_mpn_was_listed(ada, ben, part, item):
    def check(source):
        set_status(ada, item, status=MpnStatus.ACTIVE, source=source)

    check("before")
    use = world.use_mpn(ada, ben, part, item)
    check("during")
    revoke(ben, use, use.version, text="Gone")
    check("after")
    seen = [event.reason for event in events_of_part(part).filter(action="mpn.status")]
    assert seen == ["during"]
    assert MpnUse.objects.count() == 1
