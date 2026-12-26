"""Keys for programs that cannot sign in."""

from datetime import timedelta

import pytest
from django.utils import timezone

from partstudio.core.errors import Denied, Invalid
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.connections.models import ToolKey
from partstudio.platform.connections.tool_keys import create_key, person_with, remove_key
from partstudio.platform.identity.models import RoleAssignment


@pytest.fixture
def engineer(ada):
    ada.last_login = timezone.now()
    ada.save()
    return ada


def test_a_key_only_opens_the_library(engineer):
    computer, key = create_key(engineer, "  Laptop   3 ")
    assert computer.name == "Laptop 3"
    assert key.startswith("ps_") and len(key) > 40
    assert key not in str(ToolKey.objects.values())
    person = person_with(key, "KiCad 11.0.1")
    assert person == engineer and engineer.privileges > person.privileges
    assert person.privileges == {"part.view", "cad.download"}
    computer.refresh_from_db()
    assert computer.program == "KiCad 11.0.1"
    assert timezone.now() - computer.last_used_at < timedelta(seconds=10)


def test_the_time_of_use_is_not_written_on_every_request(engineer):
    computer, key = create_key(engineer, "Laptop")
    before = timezone.now() - timedelta(seconds=30)
    ToolKey.objects.update(last_used_at=before, program="KiCad 11.0.1")
    person_with(key, "KiCad 11.0.1")
    computer.refresh_from_db()
    assert computer.last_used_at == before
    person_with(key, "KiCad 11.0.2")
    computer.refresh_from_db()
    assert computer.last_used_at > before and computer.program == "KiCad 11.0.2"


@pytest.mark.parametrize("key", ["", "ps_", "ps_" + "x" * 43])
def test_other_keys_mean_nobody(engineer, key):
    create_key(engineer, "Laptop")
    assert person_with(key) is None


def test_the_checksum_is_no_key(engineer):
    computer, _ = create_key(engineer, "Laptop")
    assert person_with(computer.checksum) is None


def test_everything_counts_on_every_request(engineer):
    _, key = create_key(engineer, "Laptop")
    RoleAssignment.objects.filter(user=engineer).delete()
    with pytest.raises(Denied, match="View parts"):
        person_with(key)
    engineer.is_active = False
    engineer.save()
    assert person_with(key) is None


def test_a_key_pauses_until_the_next_sign_in(engineer, settings):
    _, key = create_key(engineer, "Laptop")
    engineer.last_login = timezone.now() - timedelta(days=settings.KICAD_SIGN_IN_DAYS + 1)
    engineer.save()
    with pytest.raises(Denied, match="Sign in"):
        person_with(key)
    engineer.last_login = timezone.now()
    engineer.save()
    assert person_with(key) == engineer


def test_only_people_who_may_use_the_library_get_a_key(viewer):
    with pytest.raises(Denied, match="Use the library in an EDA tool"):
        create_key(viewer, "Laptop")


@pytest.mark.parametrize("name", ["", "  ", "laptop", "x" * 61])
def test_a_name_tells_the_computers_apart(engineer, name):
    create_key(engineer, "Laptop")
    with pytest.raises(Invalid):
        create_key(engineer, name)


def test_two_people_can_use_the_same_name(engineer, ben):
    create_key(engineer, "Laptop")
    create_key(ben, "Laptop")


def test_a_removed_key_stops_at_once_and_stays_in_the_log(engineer, ben, boss):
    computer, key = create_key(engineer, "Laptop")
    with pytest.raises(Denied):
        remove_key(ben, computer)
    remove_key(engineer, computer)
    assert person_with(key) is None
    other, _ = create_key(engineer, "Laptop")
    remove_key(boss, other)
    events = AuditEvent.objects.filter(entity_type="tool_key").order_by("at")
    assert [event.action for event in events] == ["tool_key.created", "tool_key.removed"] * 2
    assert [event.actor for event in events] == [engineer, engineer, engineer, boss]
    assert events[0].after == {"computer": "Laptop", "person": str(engineer)}
