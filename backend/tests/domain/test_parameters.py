from collections.abc import Callable
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction

from partstudio.core.errors import Conflict, Denied, DomainError, Invalid
from partstudio.domain.parts.models import Category, Parameter, ParameterKind, ParameterValue, Part
from partstudio.domain.parts.parameters import delete_parameter, save_parameter, shown_values
from partstudio.domain.parts.queries import find_parts
from partstudio.domain.parts.units import NotAValue, parse, parse_filter, show
from partstudio.platform.reviews.steps import submit
from tests import world

Kind = ParameterKind


# --- Numbers with units ----------------------------------------------------


@pytest.mark.parametrize(
    ("text", "unit", "value"),
    [
        ("4k7", "Ω", "4700"),
        ("4.7 kΩ", "Ω", "4700"),
        ("4,7k", "Ω", "4700"),
        ("4R7", "Ω", "4.7"),
        ("0R", "Ω", "0"),
        ("10 kOhm", "Ω", "10000"),
        ("10mΩ", "Ω", "0.01"),
        ("1M", "Ω", "1000000"),
        ("10G", "Ω", "10000000000"),
        ("100nF", "F", "0.0000001"),
        ("2u2", "F", "0.0000022"),
        ("0.5p", "F", "0.0000000000005"),
        ("3V3", "V", "3.3"),
        ("±1 %", "%", "1"),
        ("-55", "°C", "-55"),
        ("1.6mm", "mm", "1.6"),
        ("16", "", "16"),
    ],
)
def test_values_are_read(text, unit, value):
    assert parse(text, unit) == Decimal(value)


@pytest.mark.parametrize(
    ("text", "unit"),
    [
        *(("", "Ω"), ("abc", "Ω"), ("4k7k", "Ω"), ("10V", "Ω"), ("1,000", "Ω"), ("5k", "mm")),
        *(("1e3", "Ω"), ("99999T", "Ω"), ("0.0000001p", "F"), ("9" * 40, ""), ("٣", "")),
    ],
)
def test_unclear_values_are_refused(text, unit):
    with pytest.raises(NotAValue):
        parse(text, unit)


@pytest.mark.parametrize(
    ("value", "unit", "shown"),
    [
        ("4700", "Ω", "4.7 kΩ"),
        ("0", "Ω", "0 Ω"),
        ("0.0000001", "F", "100 nF"),
        ("1", "%", "1%"),
        ("0.1", "W", "100 mW"),
        ("1.60", "mm", "1.6 mm"),
        ("10000000000", "Ω", "10 GΩ"),
        ("100", "", "100"),
    ],
)
def test_values_are_shown_readably(value, unit, shown):
    assert show(Decimal(value), unit) == shown


def test_filters_are_read():
    assert parse_filter("10k", "Ω") == {"exact": 10000}
    assert parse_filter("1k..10k", "Ω") == {"gte": 1000, "lte": 10000}
    assert parse_filter("..10k", "Ω") == {"lte": 10000}
    assert parse_filter("<= 1%", "%") == {"lte": 1}
    assert parse_filter(">50", "V") == {"gt": 50}
    for wrong in ("..", "<", "1..2..3"):
        with pytest.raises(NotAValue):
            parse_filter(wrong, "V")


# --- Parameters of a category ----------------------------------------------


@pytest.fixture
def params(boss, resistors) -> dict[str, Parameter]:
    def add(name: str, kind: str, **more: object) -> Parameter:
        return save_parameter(boss, resistors, name=name, kind=kind, **more)

    return {
        "ohm": add("Resistance", Kind.NUMBER, unit="Ohm", required=True),
        "tol": add("Tolerance", Kind.NUMBER, unit="%"),
        "size": add("Package", Kind.CHOICE, choices=["0402", "0603", "0603", " "]),
        "series": add("Series", Kind.TEXT),
    }


@pytest.fixture
def make(ada, resistors, params) -> Callable[..., Part]:
    def make(description: str, **values: str) -> Part:
        named = {params[key].pk: text for key, text in values.items()}
        return world.new_part(ada, resistors, description, named)

    return make


def found(category: Category, params: dict[str, Parameter], **filters: str) -> list[str]:
    sort = filters.pop("sort", "")
    if sort.lstrip("-") in params:
        down = "-" if sort.startswith("-") else ""
        sort = f"{down}{params[sort.lstrip('-')].pk}"
    query = filters.pop("q", "")
    values = {params[key].pk: text for key, text in filters.items()}
    parts = find_parts(category=category, query=query, values=values, sort=sort)
    return [part.shown.description for part in parts]


def test_search_by_value(resistors, params, make):
    make("a", ohm="10k", tol="1", size="0603", series="CRCW")
    make("b", ohm="10000", tol="5%", size="0402")
    make("c", ohm="4k7", tol="0.1")
    make("d")
    assert found(resistors, params, ohm="10 kΩ") == ["a", "b"]
    assert found(resistors, params, ohm="10k", tol="<=1") == ["a"]
    assert found(resistors, params, ohm="1k..5k") == ["c"]
    assert found(resistors, params, size="0402") == ["b"]
    assert found(resistors, params, series="crc") == ["a"]
    assert found(resistors, params, q="d") == ["d"]
    assert found(resistors, params, sort="ohm") == ["c", "a", "b", "d"]
    assert found(resistors, params, sort="-tol") == ["b", "a", "c", "d"]


def test_a_wrong_filter_names_its_field(resistors, params):
    with pytest.raises(Invalid) as error:
        found(resistors, params, ohm="<b>", tol="1")
    assert list(error.value.fields) == [f"values.{params['ohm'].pk}"]


def test_search_uses_the_approved_values(ada, ben, resistors, params, make):
    part = make("a", ohm="10k")
    world.approve_it(ada, ben, part.shown)
    draft = world.change(ada, part, values={params["ohm"].pk: "22k"})
    assert found(resistors, params, ohm="10k") == ["a"]
    assert found(resistors, params, ohm="22k") == []
    world.approve_it(ada, ben, draft)
    assert found(resistors, params, ohm="22k") == ["a"]
    assert found(resistors, params, ohm="10k") == []


def test_required_values_are_needed_before_approval(ada, make):
    revision = make("a", tol="1").shown
    with pytest.raises(Invalid, match="Resistance"):
        submit(ada, revision, revision.version)


def test_wrong_values_create_nothing(resistors, params, make):
    for wrong in ({"ohm": "lots"}, {"size": "9999"}):
        with pytest.raises(Invalid):
            make("a", **wrong)
    assert not resistors.parts.exists()


def test_the_database_protects_submitted_values(ada, make):
    revision = make("a", ohm="10k").shown
    value = ParameterValue.objects.get()
    submit(ada, revision, revision.version)
    copy = ParameterValue(revision=revision, parameter=value.parameter, text="1")
    changes: list[Callable[[], object]] = [
        lambda: ParameterValue.objects.update(text="1"),
        lambda: ParameterValue.objects.all().delete(),
        copy.save,
    ]
    for change in changes:
        with pytest.raises(DatabaseError, match="Only the values of a draft"), transaction.atomic():
            change()


def test_parameter_rules(ada, boss, resistors, params, make):
    assert params["ohm"].unit == "Ω" and params["size"].choices == ["0402", "0603"]
    assert [p.position for p in resistors.parameters.all()] == [1, 2, 3, 4]
    for wrong in (
        {"name": "resistance", "kind": Kind.TEXT},
        {"name": "Notes", "kind": Kind.TEXT},
        {"name": "Empty", "kind": Kind.CHOICE},
        {"name": "Power", "kind": Kind.NUMBER, "unit": "mW"},
    ):
        with pytest.raises(Invalid):
            save_parameter(boss, resistors, **wrong)
    part = make("a", ohm="10k", size="0402")
    with pytest.raises(DomainError, match="fixed"):
        save_parameter(
            boss, resistors, params["ohm"], name="Resistance", kind=Kind.NUMBER, unit="V"
        )
    with pytest.raises(Conflict, match="out of use"):
        delete_parameter(boss, params["ohm"])
    save_parameter(
        boss, resistors, params["ohm"], name="R", kind=Kind.NUMBER, unit="Ω", active=False
    )
    assert shown_values(part.shown)["R"] == "10 kΩ"
    delete_parameter(boss, params["series"])
    with pytest.raises(Denied):
        save_parameter(ada, resistors, name="X", kind=Kind.TEXT)


def test_new_revision_drops_values_that_are_no_longer_possible(
    ada, ben, boss, resistors, params, make
):
    part = make("a", ohm="10k", size="0402")
    world.approve_it(ada, ben, part.shown)
    save_parameter(
        boss, resistors, params["size"], name="Package", kind=Kind.CHOICE, choices=["0603"]
    )
    draft = world.change(ada, part, notes="New")
    assert shown_values(draft) == {"Resistance": "10 kΩ"}
