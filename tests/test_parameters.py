from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse

from parts import parameters, services
from parts.models import Category, Parameter, ParameterValue
from parts.search import search
from parts.units import NotAValue, parse, parse_filter, show
from sources.history import part_history

Kind = Parameter.Kind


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
    [("", "Ω"), ("abc", "Ω"), ("4k7k", "Ω"), ("10V", "Ω"), ("1,000", "Ω"), ("5k", "mm"),
     ("1e3", "Ω"), ("99999T", "Ω"), ("0.0000001p", "F"), ("9" * 40, ""), ("٣", "")],
)  # fmt: skip
def test_unclear_values_are_refused(text, unit):
    with pytest.raises(NotAValue):
        parse(text, unit)


@pytest.mark.parametrize(
    ("value", "unit", "shown"),
    [("4700", "Ω", "4.7 kΩ"), ("0", "Ω", "0 Ω"), ("0.0000001", "F", "100 nF"), ("1", "%", "1%"),
     ("0.1", "W", "100 mW"), ("1.60", "mm", "1.6 mm"), ("10000000000", "Ω", "10 GΩ"),
     ("100", "", "100")],
)  # fmt: skip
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


@pytest.fixture
def ada(make_user):
    return make_user("ada", "part.view", "part.draft", "part.submit", "category.manage")


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "part.approve")


@pytest.fixture
def category(db):
    return Category.objects.create(code="1102", name="Resistors")


@pytest.fixture
def params(ada, category):
    def add(name, kind, **more):
        return parameters.save_parameter(ada, category, name=name, kind=kind, **more)

    return {
        "ohm": add("Resistance", Kind.NUMBER, unit="Ohm", required=True),
        "tol": add("Tolerance", Kind.NUMBER, unit="%"),
        "size": add("Package", Kind.CHOICE, choices=["0402", "0603", "0603", " "]),
        "series": add("Series", Kind.TEXT),
    }


@pytest.fixture
def make(ada, category, params):
    def make(description, **values):
        values = {params[key].pk: text for key, text in values.items()}
        return services.create_part(ada, category, description=description, values=values)

    return make


def approve(ada, ben, part):
    revision = part.revisions.first()
    revision = services.submit(ada, revision, revision.version)
    return services.approve(ben, revision, revision.version)


def found(category, params=None, **filters):
    query = {params[key].field_name if key in params else key: v for key, v in filters.items()}
    if query.get("sort", "").lstrip("-") in params:
        down = "-" if query["sort"].startswith("-") else ""
        query["sort"] = down + params[query["sort"].lstrip("-")].field_name
    return [part.shown_description for part in search(category, query)[0]]


def test_search_by_value(category, params, make):
    make("a", ohm="10k", tol="1", size="0603", series="CRCW")
    make("b", ohm="10000", tol="5%", size="0402")
    make("c", ohm="4k7", tol="0.1")
    make("d")
    assert found(category, params, ohm="10 kΩ") == ["a", "b"]
    assert found(category, params, ohm="10k", tol="<=1") == ["a"]
    assert found(category, params, ohm="1k..5k") == ["c"]
    assert found(category, params, size="0402") == ["b"]
    assert found(category, params, series="crc") == ["a"]
    assert found(category, params, q="d") == ["d"]
    assert found(category, params, sort="ohm") == ["c", "a", "b", "d"]
    assert found(category, params, sort="-tol") == ["b", "a", "c", "d"]


def test_search_uses_the_approved_values(ada, ben, category, params, make):
    part = make("a", ohm="10k")
    approve(ada, ben, part)
    draft = services.start_revision(ada, part, change_reason="Wrong")
    assert found(category, params, ohm="10k") == ["a"]
    values = {params["ohm"].pk: "22k"}
    services.edit_draft(ada, draft, 1, description="a", notes="", values=values)
    assert found(category, params, ohm="22k") == []
    approve(ada, ben, part)
    assert found(category, params, ohm="22k") == ["a"]
    assert found(category, params, ohm="10k") == []


def test_history_shows_changed_values(ada, ben, params, make):
    part = make("a", ohm="10k", tol="1")
    approve(ada, ben, part)
    draft = services.start_revision(ada, part, change_reason="Wrong")
    values = {params["ohm"].pk: "22k", params["tol"].pk: ""}
    services.edit_draft(ada, draft, 1, description="a", notes="", values=values)
    changes = part_history(part)[0].changes
    assert sorted(change[:2] for change in changes) == [
        ("Resistance", "10 kΩ"),
        ("Tolerance", "1%"),
    ]
    old = part.revisions.get(revision=1)
    assert parameters.shown_values(old) == {"Resistance": "10 kΩ", "Tolerance": "1%"}


def test_required_values_are_needed_before_approval(ada, make):
    part = make("a", tol="1")
    revision = part.revisions.get()
    with pytest.raises(ValidationError, match="Resistance"):
        services.submit(ada, revision, revision.version)


def test_wrong_values_create_nothing(category, params, make):
    for wrong in ({"ohm": "lots"}, {"size": "9999"}):
        with pytest.raises(ValidationError):
            make("a", **wrong)
    assert not category.parts.exists()
    category.refresh_from_db()
    assert category.next_number == 1


def test_database_protects_submitted_values(ada, make):
    part = make("a", ohm="10k")
    revision = part.revisions.get()
    value = ParameterValue.objects.get()
    services.submit(ada, revision, revision.version)
    for change in (
        lambda: ParameterValue.objects.update(text="1"),
        lambda: ParameterValue.objects.all().delete(),
        lambda: ParameterValue.objects.create(
            revision=revision, parameter=value.parameter, text="1"
        ),
    ):
        with pytest.raises(DatabaseError, match="Only the values of a draft"), transaction.atomic():
            change()


def test_parameter_rules(ada, ben, category, params, make):
    def save(parameter=None, **data):
        return parameters.save_parameter(ada, category, parameter, **data)

    assert params["ohm"].unit == "Ω" and params["size"].choices == ["0402", "0603"]
    assert [p.position for p in category.parameters.all()] == [1, 2, 3, 4]
    for wrong in (
        {"name": "resistance", "kind": Kind.TEXT},
        {"name": "Notes", "kind": Kind.TEXT},
        {"name": "Empty", "kind": Kind.CHOICE},
        {"name": "Power", "kind": Kind.NUMBER, "unit": "mW"},
    ):
        with pytest.raises(ValidationError):
            save(**wrong)
    part = make("a", ohm="10k", size="0402")
    with pytest.raises(ValidationError, match="fixed"):
        save(params["ohm"], name="Resistance", kind=Kind.NUMBER, unit="V")
    with pytest.raises(ValidationError, match="out of use"):
        parameters.delete_parameter(ada, params["ohm"])
    save(params["ohm"], name="R", kind=Kind.NUMBER, unit="Ω", active=False)
    assert parameters.shown_values(part.revisions.get())["R"] == "10 kΩ"
    parameters.delete_parameter(ada, params["series"])
    with pytest.raises(PermissionDenied):
        parameters.save_parameter(ben, category, name="X", kind=Kind.TEXT)


def test_new_revision_drops_values_that_are_no_longer_possible(ada, ben, category, params, make):
    part = make("a", ohm="10k", size="0402")
    approve(ada, ben, part)
    parameters.save_parameter(
        ada, category, params["size"], name="Package", kind=Kind.CHOICE, choices=["0603"]
    )
    draft = services.start_revision(ada, part, change_reason="x")
    assert parameters.shown_values(draft) == {"Resistance": "10 kΩ"}


def test_whole_path_through_the_pages(client, ada, category):
    client.force_login(ada)
    url = reverse("parameter_new", args=["1102"])
    data = {"name": "Resistance", "kind": "number", "unit": "Ω", "choices": "", "active": "on"}
    assert client.post(url, data).status_code == 302
    client.post(url, {"name": "Package", "kind": "choice", "choices": "0402\n0603", "active": "on"})
    ohm, size = category.parameters.all()
    assert client.get(reverse("parameter_edit", args=[size.pk])).status_code == 200
    assert "Package" in client.get(reverse("category_detail", args=["1102"])).content.decode()

    assert "Resistance (Ω)" in client.get(reverse("part_new")).content.decode()  # the only one
    Category.objects.create(code="1201", name="Capacitors")
    assert "Choose a category" in client.get(reverse("part_new")).content.decode()
    new = reverse("part_new") + "?category=1102"
    assert "Resistance (Ω)" in client.get(new).content.decode()
    data = {"description": "Chip", "notes": "", ohm.field_name: "many", size.field_name: "0603"}
    refused = client.post(new, data).content.decode()
    assert "is not a value" in refused and 'value="many"' in refused
    assert client.post(new, data | {ohm.field_name: "4k7"})["Location"] == "/parts/1102-001/"
    assert "4.7 kΩ" in client.get("/parts/1102-001/").content.decode()

    draft = category.parts.get().revisions.get()
    edit = reverse("part_edit", args=["1102-001"])
    assert 'value="4k7"' in client.get(edit).content.decode()
    client.post(edit, data | {"source": str(draft.pk), "version": 1, ohm.field_name: "5k6"})
    assert parameters.shown_values(draft)["Resistance"] == "5.6 kΩ"

    def listed(**query):
        page = client.get(reverse("part_list"), {"category": "1102", **query})
        return page.content.decode()

    assert "5.6 kΩ" in listed(sort=ohm.field_name)
    assert "No parts match" in listed(**{ohm.field_name: "4k7"})
    assert "is not a value" in listed(**{ohm.field_name: "<b>"})
    assert client.get(reverse("part_list"), {"category": "9999"}).status_code == 200
    assert client.post(reverse("parameter_delete", args=[ohm.pk])).status_code == 302
    assert category.parameters.count() == 2


def test_one_form_for_new_and_existing_parts(client, make_user, category, params):
    rights = "part.view part.draft import.run category.manage kpn.manage".split()
    admin = make_user("admin", *rights)
    url, ohm = reverse("part_new"), params["ohm"].field_name
    other = services.create_category(admin, code="1201", name="Capacitors")
    services.reserve_numbers(admin, category, first=1, last=50, reason="Old library")

    client.force_login(make_user("engineer", "part.view", "part.draft"))
    assert "Existing number" not in client.get(url, {"category": "1102"}).content.decode()
    sent = {"category": "1102", "kpn": "1102-007", "description": "Old", ohm: "4k7"}
    assert client.post(url, sent).status_code == 403  # not created under another number
    assert not category.parts.exists()

    client.force_login(admin)
    assert "Existing number" not in client.get(url, {"category": "1201"}).content.decode()
    switched = {"category": "1102", "choose": "1", "description": "Half written"}
    page = client.post(url, switched).content.decode()
    assert "1102-001 to 1102-050" in page and "Resistance" in page
    assert 'value="Half written"' in page and "errorlist" not in page
    assert not category.parts.exists()
    wrong = client.post(url, {**sent, "kpn": "1201-001"}).content.decode()
    assert "start with 1102-" in wrong and 'value="Old"' in wrong
    assert client.post(url, sent)["Location"] == "/parts/1102-007/"  # with its parameters
    assert parameters.shown_values(category.parts.get().revisions.get())["Resistance"] == "4.7 kΩ"
    assert client.post(url, {**sent, "kpn": ""})["Location"] == "/parts/1102-051/"

    # The range closes while the form is open.
    services.close_reservation(admin, category.reservations.get())
    late = client.post(url, {**sent, "kpn": "1102-008"}).content.decode()
    assert "is closed" in late and category.parts.count() == 2

    # A category without new parts still takes the existing ones.
    services.reserve_numbers(admin, other, first=1, last=9, reason="Old library")
    services.update_category(admin, other, name="Capacitors", description="", active=False)
    sent = {"category": "1201", "description": "100n"}
    assert "This field is required" in client.post(url, sent).content.decode()
    assert client.post(url, {**sent, "kpn": "1201-003"})["Location"] == "/parts/1201-003/"


def test_only_category_managers_change_parameters(client, ben, params):
    client.force_login(ben)
    assert client.get(reverse("parameter_new", args=["1102"])).status_code == 403
    pk = params["ohm"].pk
    assert client.post(reverse("parameter_edit", args=[pk])).status_code == 403
    assert client.post(reverse("parameter_delete", args=[pk])).status_code == 403


def test_every_part_page_asks_the_database_a_fixed_number_of_times(
    client, ben, params, make, django_assert_max_num_queries
):
    for number in range(12):
        make(f"part {number}", ohm="10k", tol="1", size="0603")
    client.force_login(ben)
    with django_assert_max_num_queries(16):
        client.get(reverse("part_list"), {"category": "1102"})
