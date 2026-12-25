import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

import partstudio
from partstudio.platform.audit.log import about, differing, record, record_change
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.audit.search import actors, find_events
from partstudio.platform.audit.vocabulary import areas, label, labels
from partstudio.platform.reviews.models import Step
from partstudio.platform.reviews.workflow import workflows


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_auditevent SET action = 'x'", "DELETE FROM audit_auditevent"]
)
def test_the_database_refuses_to_change_the_log(ada, sql):
    record(ada, "role.created", ada)
    with (
        pytest.raises(DatabaseError, match="cannot be changed"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(sql)
    assert AuditEvent.objects.count() == 1


def test_only_what_differs_is_recorded(ada):
    before, after = {"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}
    assert differing(before, after) == ({"b": 2, "c": None}, {"b": 3, "c": 4})
    assert record_change(ada, "role.changed", ada, before, after)
    assert not record_change(ada, "role.changed", ada, before, dict(before))
    event = AuditEvent.objects.get()
    assert (event.before, event.after) == ({"b": 2, "c": None}, {"b": 3, "c": 4})
    assert (event.entity_type, event.entity_id, event.entity_label) == ("user", str(ada.pk), "ada")


def test_the_name_of_that_time_is_kept(ada):
    record(ada, "role.changed", ada)
    ada.first_name = "Adele"
    ada.save()
    assert AuditEvent.objects.get().actor_label == "ada"


def test_events_about_items(ada, ben):
    record(ada, "user.changed", ada)
    record(ada, "user.changed", ben)
    assert [event.entity_label for event in AuditEvent.objects.filter(about([ben]))] == ["ben"]
    assert not AuditEvent.objects.filter(about([])).exists()


def test_filters(ada, ben):
    record(ada, "role.changed", ada, before={"color": "red"}, after={"color": "XXL"})
    record(ben, "user.changed", ben, after={"kept": "value"}, reason="50% off")
    record(None, "user.groups_synced", ben, after={"unit_name": "kΩ"})

    def found(**query):
        return [event.action for event in find_events(**query)]

    assert found() == ["user.groups_synced", "user.changed", "role.changed"]
    assert found(actor=ben.pk) == ["user.changed"]
    assert found(by_system=True) == ["user.groups_synced"]
    # Words may stand in different places: the action, the change and the reason.
    assert found(query="ROLE xxl") == ["role.changed"]
    assert found(query="unit kω") == ["user.groups_synced"]
    assert found(query="50%") == ["user.changed"]
    assert found(query="red", actor=ben.pk) == []
    assert found(query="zz") == []
    assert found(area="access", query="kω") == ["user.groups_synced"] and found(area="parts") == []
    today = timezone.localdate()
    assert len(found(first=today, last=today)) == 3 and len(found(last=date.max)) == 3
    assert found(last=today - timedelta(days=1)) == []
    assert actors() == [(ada.pk, "ada"), (ben.pk, "ben")]


def test_every_recorded_action_has_a_readable_name():
    source = "".join(
        path.read_text(encoding="utf-8")
        for path in Path(partstudio.__file__).parent.glob("*/*/*.py")
    )
    pattern = r"record(?:_change)?\(\s*\w+,\s*(?:self\._action\()?\"([a-z_]+\.[a-z_]+)\""
    used = set(re.findall(pattern, source))
    assert len(used) > 40 and used <= set(labels)
    for workflow in workflows():
        for step in Step:
            assert label(f"{workflow.kind}.{step}") != f"{workflow.kind}.{step}"


def test_every_kind_of_item_belongs_to_one_area():
    listed = [kind for area in areas.values() for kind in area.types]
    assert len(listed) == len(set(listed)) and {"part", "mpn", "pcb_revision", "user"} <= set(
        listed
    )
