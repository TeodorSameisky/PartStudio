from datetime import date, timedelta

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from partstudio.core.errors import Conflict, Invalid, NeedsConfirmation, Outdated
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus
from partstudio.domain.manufacturers.mpns import (
    MpnDetails,
    check_due,
    create_mpn,
    is_check_due,
    set_status,
    update_mpn,
)
from partstudio.domain.manufacturers.queries import find_mpns
from partstudio.domain.parts.queries import events_of_mpn
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.reviews.steps import discard, restore, submit
from tests import world


def check(actor, item, status, source="Website", last_buy_date=None):
    return set_status(
        actor, item, status=MpnStatus(status), source=source, last_buy_date=last_buy_date
    )


def test_a_similar_mpn_needs_confirmation_and_the_same_is_refused(ada):
    world.new_mpn(ada, "LM358-N", "TI")
    with pytest.raises(NeedsConfirmation, match="looks similar"):
        create_mpn(ada, MpnDetails("TI", "lm358n"))
    with pytest.raises(Conflict, match="already exists"):
        world.new_mpn(ada, "LM358-N", "TI")
    world.new_mpn(ada, "LM358-N", "Onsemi")
    assert ManufacturerPart.objects.count() == 2


@pytest.mark.parametrize("names", [("--", "Vishay"), (" ", "Vishay"), ("X1", "?")])
def test_empty_names_are_refused(ada, names):
    with pytest.raises(Invalid):
        world.new_mpn(ada, *names)
    assert not ManufacturerPart.objects.exists()


def test_only_web_links_lead_to_datasheets(ada):
    with pytest.raises(Invalid) as error:
        world.new_mpn(ada, datasheet_url="javascript:alert(1)")
    assert list(error.value.fields) == ["datasheet_url"]


def test_an_approved_mpn_keeps_its_identity(ada, ben):
    item = world.new_mpn(ada, "CRCW0603")
    item = update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0402", "a"))
    item = world.approve_it(ada, ben, item)
    with pytest.raises(Conflict, match="fixed"):
        update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0805"), reason="Typo")
    with pytest.raises(Invalid, match="why"):
        update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0402", "b"))
    changed = update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0402", "b"), reason="x")
    assert (changed.description, changed.is_approved) == ("b", True)
    with pytest.raises(Outdated):
        update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0402", "c"), reason="x")


def test_the_database_keeps_the_identity_too(ada, ben):
    item = world.approved_mpn(ada, ben)
    with pytest.raises(DatabaseError), transaction.atomic():
        ManufacturerPart.objects.filter(pk=item.pk).update(mpn="OTHER")
    with pytest.raises(DatabaseError), transaction.atomic():
        item.delete()


def test_an_mpn_in_review_cannot_be_changed(ada):
    item = world.new_mpn(ada)
    item = submit(ada, item, item.version)
    with pytest.raises(Conflict, match="Take it back"):
        update_mpn(ada, item, item.version, MpnDetails("Vishay", "X"))


def test_saving_without_a_change_adds_nothing(ada):
    item = world.new_mpn(ada)
    same = update_mpn(ada, item, item.version, MpnDetails("Vishay", "CRCW0603"))
    assert same.version == item.version and events_of_mpn(item).count() == 1


def test_a_discarded_mpn_can_be_restored(ada):
    item = world.new_mpn(ada)
    gone = discard(ada, item, item.version, text="Wrong")
    assert item not in find_mpns() and item in find_mpns(state="discarded")
    with pytest.raises(Conflict, match="Restore it"):
        create_mpn(ada, MpnDetails("Vishay", "CRCW0603"))
    with pytest.raises(Conflict, match="Restore it"):
        check(ada, gone, "active")
    assert restore(ada, gone, gone.version).state == "draft"


# --- Status ----------------------------------------------------------------


def test_the_status_is_recorded_with_its_history(ada):
    item = check(ada, world.new_mpn(ada), "active")
    item = check(ada, item, "last_buy", last_buy_date=date(2027, 6, 1))
    assert (item.status, item.last_buy_date) == ("last_buy", date(2027, 6, 1))
    assert [entry.status for entry in item.status_history.all()] == ["last_buy", "active"]
    item = check(ada, item, "obsolete", last_buy_date=date(2027, 6, 1))
    assert item.last_buy_date is None
    changes = AuditEvent.objects.filter(action="mpn.status")
    assert changes.count() == 3
    first = changes.earliest("at")
    assert (first.before["status"], first.after["status"]) == ("Unknown", "Active")


@pytest.mark.parametrize(("status", "source"), [("last_buy", "x"), ("active", " ")])
def test_an_incomplete_status_is_refused(ada, status, source):
    item = world.new_mpn(ada)
    with pytest.raises(Invalid):
        check(ada, item, status, source)
    assert not item.status_history.exists()


def test_a_status_check_becomes_due(ada):
    never, fresh, old, gone = (world.new_mpn(ada, f"A{n}") for n in range(4))
    for item in (fresh, old):
        check(ada, item, "active")
    check(ada, gone, "obsolete")
    long_ago = timezone.now() - timedelta(days=400)
    ManufacturerPart.objects.filter(pk__in=[old.pk, gone.pk]).update(checked_at=long_ago)
    assert set(check_due(ManufacturerPart.objects.all())) == {never, old}
    for item in ManufacturerPart.objects.all():
        assert is_check_due(item) is (item in (never, old))


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE manufacturers_statusrecord SET source = 'x'",
        "DELETE FROM manufacturers_statusrecord",
    ],
)
def test_the_database_keeps_the_status_history(ada, sql):
    check(ada, world.new_mpn(ada), "active")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


# --- Search ----------------------------------------------------------------


def test_find_mpns(ada):
    plain = world.new_mpn(ada, "CRCW-0603", "Vishay", description="Chip", rohs="compliant")
    special = world.new_mpn(ada, "XFMR-1", "Würth", custom_made=True)
    check(ada, special, "nrnd")
    for wanted, found in (
        ({"query": "crcw 0603"}, plain),
        ({"query": "vish"}, plain),
        ({"query": "chip"}, plain),
        ({"rohs": "compliant"}, plain),
        ({"custom_made": True}, special),
        ({"custom_made": False}, plain),
        ({"status": "nrnd"}, special),
        ({"due": True}, plain),
    ):
        assert list(find_mpns(**wanted)) == [found], wanted
    assert not find_mpns(query="nothing")
