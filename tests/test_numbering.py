from concurrent.futures import ThreadPoolExecutor

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction

from parts import services
from parts.models import Category, NumberReservation, Part

EVERYTHING = ["category.manage", "kpn.manage", "part.view", "part.draft", "import.run"]


@pytest.fixture
def admin(make_user):
    return make_user("admin", *EVERYTHING)


@pytest.fixture
def resistors(admin):
    return services.create_category(admin, code="1102", name="Resistors")


def new(actor, category):
    return services.create_part(actor, category, description="Resistor").kpn


def existing(actor, kpn):
    return services.create_existing_part(actor, kpn, description="Old resistor")


def reserve(actor, category, first, last):
    return services.reserve_numbers(actor, category, first=first, last=last, reason="Migration")


def test_numbers_count_up_in_each_category(admin, resistors):
    capacitors = services.create_category(admin, code="1201", name="Capacitors")
    assert [new(admin, resistors), new(admin, resistors)] == ["1102-001", "1102-002"]
    assert new(admin, capacitors) == "1201-001"


def test_numbers_grow_after_999(admin, resistors):
    Category.objects.update(next_number=999)
    assert [new(admin, resistors), new(admin, resistors)] == ["1102-999", "1102-1000"]


def test_automatic_numbers_skip_reserved_ranges(admin, resistors):
    new(admin, resistors)
    reserve(admin, resistors, 3, 10)
    reserve(admin, resistors, 11, 20)
    assert [new(admin, resistors), new(admin, resistors)] == ["1102-002", "1102-021"]


def test_existing_part_keeps_its_reserved_number(admin, resistors):
    reserve(admin, resistors, 1, 500)
    part = existing(admin, " 1102-037 ")
    assert (part.kpn, part.origin) == ("1102-037", Part.Origin.EXISTING)
    with pytest.raises(ValidationError, match="already exists"):
        existing(admin, "1102-037")
    assert new(admin, resistors) == "1102-501"


@pytest.mark.parametrize(
    "kpn", ["1102-501", "9999-001", "1102-1", "1102-0012", "1102 001", "1102-000", "x", ""]
)
def test_numbers_outside_a_reservation_are_refused(admin, resistors, kpn):
    reserve(admin, resistors, 1, 500)
    with pytest.raises(ValidationError):
        existing(admin, kpn)


def test_closed_range_stays_blocked(admin, resistors):
    reservation = reserve(admin, resistors, 1, 5)
    existing(admin, "1102-001")
    services.close_reservation(admin, reservation)
    with pytest.raises(ValidationError, match="closed"):
        existing(admin, "1102-002")
    assert new(admin, resistors) == "1102-006"


def test_only_an_unused_reservation_can_be_removed(admin, resistors):
    used, unused = reserve(admin, resistors, 1, 5), reserve(admin, resistors, 6, 9)
    existing(admin, "1102-001")
    with pytest.raises(ValidationError, match="in use"):
        services.delete_reservation(admin, used)
    services.delete_reservation(admin, unused)
    assert new(admin, resistors) == "1102-006"


@pytest.mark.parametrize("bounds", [(5, 15), (15, 25), (12, 13), (1, 99), (9, 8), (0, 3), (3, 3)])
def test_bad_ranges_are_refused(admin, resistors, bounds):
    Category.objects.update(next_number=3)
    new(admin, resistors)  # 1102-003
    reserve(admin, resistors, 10, 20)
    with pytest.raises(ValidationError):
        reserve(admin, resistors, *bounds)
    assert NumberReservation.objects.count() == 1


@pytest.mark.parametrize("code", ["110", "11020", "abcd", "1102\n", "１１０２"])
def test_category_code_is_four_digits(admin, code):
    with pytest.raises(ValidationError):
        services.create_category(admin, code=code, name="Odd")


def test_inactive_category_gives_no_numbers(admin, resistors):
    services.update_category(admin, resistors, name="Resistors", description="", active=False)
    with pytest.raises(ValidationError, match="no new parts"):
        new(admin, resistors)


def test_failed_creation_uses_no_number(admin, resistors):
    with pytest.raises(ValidationError):
        services.create_part(admin, resistors, description="")
    assert new(admin, resistors) == "1102-001"


def test_each_action_needs_its_privilege(make_user, resistors):
    engineer, viewer = make_user("engineer", "part.draft"), make_user("viewer", "part.view")
    for call in (
        lambda: reserve(engineer, resistors, 1, 5),
        lambda: existing(engineer, "1102-001"),
        lambda: services.create_category(engineer, code="1300", name="Diodes"),
        lambda: new(viewer, resistors),
    ):
        with pytest.raises(PermissionDenied):
            call()


@pytest.mark.parametrize(
    "sql", ["UPDATE parts_part SET kpn = '1102-999'", "DELETE FROM parts_part"]
)
def test_database_keeps_numbers_permanent(admin, resistors, sql):
    new(admin, resistors)
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("position", [0, 5, 20])
def test_simultaneous_requests(admin, resistors, position):
    """Numbers stay unique, and none falls into a range reserved at the same moment."""

    def work(index):
        try:
            return reserve(admin, resistors, 20, 60) if index == position else new(admin, resistors)
        except ValidationError:
            return None  # the range was already in use, so it was refused
        finally:
            connection.close()

    with ThreadPoolExecutor(12) as pool:
        list(pool.map(work, range(41)))
    numbers = set(Part.objects.values_list("number", flat=True))
    assert len(numbers) == 40
    if NumberReservation.objects.exists():
        assert not numbers & set(range(20, 61))
        assert max(numbers) == 81
    else:
        assert numbers == set(range(1, 41))
