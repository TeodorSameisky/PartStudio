from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from django.db import DatabaseError, connection, transaction

from partstudio.core.errors import Conflict, Denied, DomainError, Invalid
from partstudio.domain.parts.categories import create_category, update_category
from partstudio.domain.parts.models import (
    Category,
    NumberReservation,
    Organisation,
    Part,
    PartOrigin,
)
from partstudio.domain.parts.numbering import (
    accept_number,
    close_reservation,
    delete_reservation,
    next_kpn,
    parts_in_ranges,
    reserve_numbers,
    save_organisation,
)
from partstudio.domain.parts.revisions import (
    PartContent,
    PartIdentity,
    change_part,
    create_existing_part,
    create_part,
)
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import User
from tests import world


def new(actor: User, category: Category, organisation: Organisation | None = None) -> str:
    return create_part(actor, organisation or world.main(), category, PartContent("Resistor")).kpn


def existing(
    actor: User, category: Category, kpn: str, organisation: Organisation | None = None
) -> Part:
    identity = PartIdentity(organisation or world.main(), category, kpn)
    return create_existing_part(actor, identity, PartContent("Old resistor"))


def reserve(actor: User, category: Category, first: int, last: int) -> NumberReservation:
    return reserve_numbers(
        actor, world.main(), category, first=first, last=last, reason="Migration"
    )


@pytest.fixture
def capacitors(boss: User) -> Category:
    return create_category(boss, code="1201", name="Capacitors")


@pytest.fixture
def berlin(boss: User) -> Organisation:
    """Its numbers follow no rule, so people enter them."""
    return save_organisation(boss, name="Berlin", takes_existing=True)


# --- Numbers that PartStudio issues ----------------------------------------


def test_numbers_count_up_in_each_category(ada, resistors, capacitors):
    assert [new(ada, resistors), new(ada, resistors)] == ["1102-001", "1102-002"]
    assert new(ada, capacitors) == "1201-001"


def test_numbers_grow_after_999(boss, resistors):
    reserve(boss, resistors, 1, 998)
    assert [new(boss, resistors), new(boss, resistors)] == ["1102-999", "1102-1000"]


def test_automatic_numbers_skip_reserved_ranges(boss, resistors):
    new(boss, resistors)
    reserve(boss, resistors, 3, 10)
    reserve(boss, resistors, 11, 20)
    assert [new(boss, resistors), new(boss, resistors)] == ["1102-002", "1102-021"]


def test_inactive_category_gives_no_numbers(boss, resistors):
    update_category(boss, resistors, name="Resistors", description="", active=False)
    with pytest.raises(Conflict, match="no new parts"):
        new(boss, resistors)


def test_failed_creation_uses_no_number(ada, resistors):
    with pytest.raises(Invalid):
        create_part(ada, world.main(), resistors, PartContent(""))
    assert new(ada, resistors) == "1102-001"


# --- Several organisations -------------------------------------------------


def test_every_organisation_numbers_in_its_own_way(boss, ada, resistors, capacitors, berlin):
    munich = save_organisation(boss, name="Munich", pattern="M-#####")
    assert [new(ada, resistors, munich), new(ada, capacitors, munich)] == ["M-00001", "M-00002"]
    assert new(ada, resistors) == "1102-001"
    part = existing(ada, resistors, "  R0603-10K/1% ", berlin)
    assert (part.kpn, part.origin, part.organisation) == (
        "R0603-10K/1%",
        PartOrigin.EXISTING,
        berlin,
    )
    with pytest.raises(Invalid, match="issues none for Berlin"):
        new(ada, resistors, berlin)


def test_a_number_exists_only_once(boss, ada, resistors, berlin):
    existing(ada, resistors, "R-10k", berlin)
    paris = save_organisation(boss, name="Paris", takes_existing=True)
    for kpn in ("R-10k", "r-10K"):
        with pytest.raises(Invalid, match=r"R-10k already exists\. It is a part of Berlin"):
            existing(ada, resistors, kpn, paris)


def test_a_number_that_a_tool_could_not_tell_from_another_one(ada, resistors, berlin):
    """KiCad writes _ for characters such as /, and shows only one part of each name."""
    part = existing(ada, resistors, "C0805-1u/25", berlin)
    for kpn in ("C0805-1U_25", "C0805-1U:25"):
        with pytest.raises(Invalid, match="too similar to C0805-1u/25: both are called"):
            existing(ada, resistors, kpn, berlin)
    existing(ada, resistors, "C0805-1U25", berlin)
    assert accept_number(berlin, resistors, "C0805-1U_25", of=part) == "C0805-1U_25"


def test_automatic_numbers_skip_those_of_other_organisations(boss, ada, resistors, berlin):
    existing(ada, resistors, "1102-001", berlin)
    assert new(ada, resistors) == "1102-002"


@pytest.mark.parametrize("kpn", ["", "  ", "---", "new", "x" * 61, "10k\x07"])
def test_what_is_not_a_number(ada, resistors, berlin, kpn):
    with pytest.raises(Invalid) as error:
        existing(ada, resistors, kpn, berlin)
    assert list(error.value.fields) == ["kpn"]


def test_an_organisation_can_be_closed_for_new_parts(boss, ada, resistors):
    closed = save_organisation(boss, name="Old company")
    for create in (
        lambda: new(ada, resistors, closed),
        lambda: existing(ada, resistors, "R-1", closed),
    ):
        with pytest.raises(Conflict, match="Old company accepts no new parts"):
            create()


def test_numbers_without_a_rule_need_an_open_category(boss, ada, resistors, berlin):
    update_category(boss, resistors, name="Resistors", description="", active=False)
    with pytest.raises(Conflict, match="no new parts"):
        existing(ada, resistors, "R-1", berlin)


@pytest.mark.parametrize(
    ("pattern", "problem"),
    [
        ("{category}-", "one group of #"),
        ("##-##", "one group of #"),
        ("P#########", "at most 8 digits"),
        ("{category}{category}#", "only letters"),
        ("{kind}-#", "only letters"),
        ("P/###", "only letters"),
        ("Ä###", "only letters"),
        ("x" * 40 + "#", "at most 40"),
    ],
)
def test_bad_patterns_are_refused(boss, pattern, problem):
    with pytest.raises(Invalid, match=problem) as error:
        save_organisation(boss, name="Odd", pattern=pattern)
    assert list(error.value.fields) == ["pattern"]


def test_names_and_patterns_are_not_used_twice(boss):
    for fields in ({"name": "MAIN"}, {"name": "Copy", "pattern": "{category}-###"}):
        with pytest.raises(Invalid):
            save_organisation(boss, **fields)
    for name in ("Without", "Also without"):
        save_organisation(boss, name=name)


def test_a_pattern_can_change(boss, ada, resistors):
    """New numbers follow the highest that looks like the new pattern."""
    berlin = save_organisation(boss, name="Berlin", takes_existing=True)
    for kpn in ("B-0007", "B-41", "B-X", "C-0099"):
        existing(ada, resistors, kpn, berlin)
    berlin = save_organisation(boss, berlin, name="Berlin", pattern="B-####")
    assert new(ada, resistors, berlin) == "B-0042"
    berlin = save_organisation(boss, berlin, name="Berlin", pattern="B-{category}-#")
    assert new(ada, resistors, berlin) == "B-1102-1"
    event = AuditEvent.objects.filter(action="organisation.changed").first()
    assert (event.before, event.after) == (
        {"pattern": "B-####"},
        {"pattern": "B-{category}-#"},
    )


# --- Numbers that parts already have ---------------------------------------


def test_existing_part_keeps_its_reserved_number(boss, resistors):
    reserve(boss, resistors, 1, 500)
    part = existing(boss, resistors, " 1102-037 ")
    assert (part.kpn, part.origin) == ("1102-037", PartOrigin.EXISTING)
    with pytest.raises(Invalid, match="already exists"):
        existing(boss, resistors, "1102-037")
    assert new(boss, resistors) == "1102-501"


@pytest.mark.parametrize(
    "kpn", ["1102-501", "9999-001", "1102-1", "1102-0012", "1102 001", "1102-000", "x", ""]
)
def test_numbers_outside_a_reservation_are_refused(boss, resistors, kpn):
    reserve(boss, resistors, 1, 500)
    with pytest.raises(Invalid) as error:
        existing(boss, resistors, kpn)
    assert list(error.value.fields) == ["kpn"]


def test_a_number_names_its_category(boss, resistors, capacitors):
    reserve(boss, capacitors, 1, 500)
    with pytest.raises(Invalid, match="a number for the category 1201 Capacitors"):
        existing(boss, resistors, "1201-005")


def test_other_numbers_next_to_issued_ones(boss, resistors):
    """An organisation can have old numbers without a rule and new ones with one."""
    save_organisation(
        boss, world.main(), name="Main", pattern="{category}-###", takes_existing=True
    )
    assert existing(boss, resistors, "R0603-10K-1").kpn == "R0603-10K-1"
    assert existing(boss, resistors, "9999-001").kpn == "9999-001"  # there is no such category
    with pytest.raises(Invalid, match="not in a range reserved"):
        existing(boss, resistors, "1102-005")
    assert new(boss, resistors) == "1102-001"


def test_closed_range_stays_blocked(boss, resistors):
    reservation = reserve(boss, resistors, 1, 5)
    existing(boss, resistors, "1102-001")
    close_reservation(boss, reservation)
    with pytest.raises(Invalid, match="closed"):
        existing(boss, resistors, "1102-002")
    assert new(boss, resistors) == "1102-006"


def test_only_an_unused_reservation_can_be_removed(boss, resistors):
    used, unused = reserve(boss, resistors, 1, 5), reserve(boss, resistors, 6, 9)
    existing(boss, resistors, "1102-001")
    assert parts_in_ranges(world.main()) == {used.pk: 1}
    with pytest.raises(Conflict, match="in use"):
        delete_reservation(boss, used)
    delete_reservation(boss, unused)
    assert new(boss, resistors) == "1102-006"


@pytest.mark.parametrize("bounds", [(5, 15), (15, 25), (12, 13), (1, 99), (9, 8), (0, 3), (1, 3)])
def test_bad_ranges_are_refused(boss, resistors, bounds):
    new(boss, resistors)  # 1102-001
    reserve(boss, resistors, 10, 20)
    with pytest.raises(DomainError):
        reserve(boss, resistors, *bounds)
    assert NumberReservation.objects.count() == 1


def test_a_range_belongs_to_the_pattern(boss, resistors, berlin):
    with pytest.raises(Conflict, match="issues no numbers for Berlin"):
        reserve_numbers(boss, berlin, resistors, first=1, last=5, reason="Old")
    munich = save_organisation(boss, name="Munich", pattern="M-###")
    old = reserve_numbers(boss, munich, resistors, first=1, last=5, reason="Old")
    assert (str(old), old.category) == ("M-001 to M-005", None)
    munich = save_organisation(boss, munich, name="Munich", pattern="MUC-###")
    assert next_kpn(munich, resistors) == "MUC-001"
    assert str(NumberReservation.objects.get(pk=old.pk)) == "M-001 to M-005"


def test_a_reservation_needs_a_category(boss):
    with pytest.raises(Invalid, match="Choose the category"):
        reserve_numbers(boss, world.main(), first=1, last=5, reason="Old")


# --- Corrections before the first approval ---------------------------------


def correct(actor: User, part: Part, **fields: Any) -> Part:
    """Save the edit page with another number, category or organisation."""
    part.refresh_from_db()
    now = {"organisation": part.organisation, "category": part.category, "kpn": part.kpn}
    revision = part.revisions.filter(state="draft").first() or part.shown
    change_part(
        actor,
        part,
        revision.pk,
        revision.version,
        PartContent("Old resistor"),
        identity=PartIdentity(**{**now, **fields}),
        reason="Typing error",
    )
    part.refresh_from_db()
    return part


def test_a_typed_number_can_be_corrected(ada, ben, resistors, capacitors, berlin):
    part = correct(ada, existing(ada, resistors, "C-1OO", berlin), kpn="C-100", category=capacitors)
    assert (part.kpn, part.category) == ("C-100", capacitors)
    event = AuditEvent.objects.get(action="part.corrected")
    assert event.before == {"number": "C-1OO", "category": "1102 Resistors"}
    assert event.after == {"number": "C-100", "category": "1201 Capacitors"}
    world.approve_it(ada, ben, part.shown)
    with pytest.raises(Conflict, match="fixed"):
        correct(ada, part, kpn="C-101")


def test_values_of_the_wrong_category_are_dropped(boss, ada, resistors, capacitors, berlin):
    resistance = world.parameter(boss, resistors, "Resistance", unit="Ω")
    identity = PartIdentity(berlin, resistors, "C-100")
    part = create_existing_part(ada, identity, PartContent("100 nF", values={resistance.pk: "1"}))
    correct(ada, part, category=capacitors)
    assert not part.shown.values.exists()
    event = AuditEvent.objects.get(action="part_revision.edited")
    assert (event.before["Resistance"], event.after["Resistance"]) == ("1 Ω", None)


def test_an_issued_number_is_fixed(ada, draft_part, berlin):
    with pytest.raises(Conflict, match="fixed"):
        correct(ada, draft_part, organisation=berlin, kpn="R-1")


# --- Rights, and what the database guarantees ------------------------------


def test_each_action_needs_its_privilege(ada, viewer, resistors, berlin):
    calls: list[Callable[[], Any]] = [
        lambda: reserve(ada, resistors, 1, 5),
        lambda: existing(ada, resistors, "1102-001"),
        lambda: save_organisation(ada, name="Paris"),
        lambda: create_category(ada, code="1300", name="Diodes"),
        lambda: new(viewer, resistors),
        lambda: existing(viewer, resistors, "R-1", berlin),
    ]
    for call in calls:
        with pytest.raises(Denied):
            call()
    assert existing(ada, resistors, "R-1", berlin).kpn == "R-1"


@pytest.mark.parametrize("code", ["110", "11020", "abcd", "1102\n", "１１０２"])
def test_category_code_is_four_digits(boss, code):
    with pytest.raises(Invalid):
        create_category(boss, code=code, name="Odd")


@pytest.mark.parametrize(
    "sql", ["UPDATE parts_part SET kpn = '1102-999'", "DELETE FROM parts_part"]
)
def test_the_database_keeps_numbers_permanent(ada, resistors, sql):
    new(ada, resistors)
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


def test_the_database_fixes_a_typed_number_with_its_approval(ada, ben, resistors, berlin):
    part = existing(ada, resistors, "R-1", berlin)
    Part.objects.update(kpn="R-2")
    world.approve_it(ada, ben, part.shown)
    for fields in ({"kpn": "R-3"}, {"organisation": world.main()}, {"current": None}):
        with pytest.raises(DatabaseError), transaction.atomic():
            Part.objects.update(**fields)


def test_lists_sort_numbers_as_people_do(ada, resistors, berlin):
    for kpn in ("R10", "r2", "R0603-10K", "1102-1000", "1102-999", "R0603-2K", "R 1", "Ä1"):
        existing(ada, resistors, kpn, berlin)
    found = list(Part.objects.values_list("kpn", flat=True))
    assert found[:2] == ["1102-999", "1102-1000"]
    assert found[2:] == ["R 1", "r2", "R10", "R0603-2K", "R0603-10K", "Ä1"]


@pytest.mark.parametrize("position", [0, 5, 20])
def test_simultaneous_requests(committed_db, boss, resistors, position):
    """Numbers stay unique, and none falls into a range reserved at the same moment."""

    def work(index: int) -> object:
        try:
            return reserve(boss, resistors, 20, 60) if index == position else new(boss, resistors)
        except DomainError:
            return None  # the range was already in use, so it was refused
        finally:
            connection.close()

    with ThreadPoolExecutor(12) as pool:
        list(pool.map(work, range(41)))
    numbers = {int(kpn[5:]) for kpn in Part.objects.values_list("kpn", flat=True)}
    assert len(numbers) == 40
    if NumberReservation.objects.exists():
        assert not numbers & set(range(20, 61))
        assert max(numbers) == 81
    else:
        assert numbers == set(range(1, 41))
