"""The import of a database that the first version itself has written, with every state."""

import io
from collections.abc import Iterator
from datetime import date
from typing import Any

import psycopg
import pytest
from django.core.management import CommandError, call_command
from django.db import connection, transaction
from django.db.utils import IntegrityError, InternalError

from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.avl import listed_uses, uses_decided_with
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    NumberReservation,
    Organisation,
    Part,
    PartRevision,
)
from partstudio.domain.parts.numbering import next_kpn
from partstudio.domain.parts.revisions import PartContent, create_part
from partstudio.domain.pricing.cost import calculate
from partstudio.domain.pricing.models import ExchangeRate, Offer, Provider, Purchase
from partstudio.domain.pricing.offers import offers_for, price_lists
from partstudio.domain.products.models import BomDownload, Pcb, PcbRevision, Product
from partstudio.domain.products.usage import product_needs, where_used
from partstudio.insights.health import bom_health
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.audit.vocabulary import areas, labels
from partstudio.platform.connections.rules import allowed
from partstudio.platform.identity.models import GroupMapping, Role, RolePrivilege, User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import conversation, inbox, last_move, pending
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import approve
from partstudio.platform.reviews.workflow import is_own_work


def run(url: str) -> str:
    """The command also compares the files, which this test does not have."""
    output = io.StringIO()
    with pytest.raises(CommandError, match="missing"):
        call_command("import_first_version", url, stdout=output)
    return output.getvalue()


@pytest.fixture(scope="module")
def imported_once(
    django_db_setup: None, django_db_blocker: Any, old_database: str
) -> Iterator[str]:
    """Every test starts from the same import and changes nothing for the others."""
    with django_db_blocker.unblock(), transaction.atomic():
        # The worker of the new version can be faster than the person who starts the import.
        ExchangeRate.objects.create(currency="USD", rate=2, published_on=date(2026, 12, 20))
        yield run(old_database)
        transaction.set_rollback(True)


@pytest.fixture
def imported(imported_once: str, db: None) -> str:
    return imported_once


def person(name: str) -> User:
    return User.objects.get(username=name)


def part(kpn: str) -> Part:
    return Part.objects.get(kpn=kpn)


# --- What is there afterwards ----------------------------------------------


def test_everything_was_copied(imported: str) -> None:
    lines = [line.split(maxsplit=1) for line in imported.splitlines()]
    counts = {line[1]: int(line[0]) for line in lines if line[0].isdigit()}
    assert counts["people"] == 5 and counts["parts"] == Part.objects.count() == 7
    assert counts["audit events"] == AuditEvent.objects.count() > 100
    assert "Everything was copied." in imported


def test_people_keep_their_sign_in_and_roles(imported: str) -> None:
    ada = person("ada")
    assert str(ada) == "Ada Example" and ada.picture and ada.picture.thumbnail
    assert ada.socialaccount_set.get().uid == "uid-ada"
    assert ada.emailaddress_set.get().verified
    roles = {one.role.name: one.source for one in ada.assignments.all()}
    assert roles == {"Engineer": "manual", "Librarian": "manual", "Buyer": "group"}
    assert "cost.edit" in ada.privileges and "part.approve" not in ada.privileges
    # She is a librarian too, but only administrators manage categories now.
    assert "category.manage" not in ada.privileges and person("rescue").may(Privilege.PART_VIEW)
    managers = RolePrivilege.objects.filter(privilege="category.manage")
    assert [one.role.name for one in managers] == ["Administrator"]
    assert "not: Librarian." in imported
    assert set(RolePrivilege.objects.values_list("privilege", flat=True)) <= set(Privilege)
    assert person("rescue").is_superuser and person("rescue").check_password("not-a-real-password")
    assert not person("dan").is_active
    assert Role.objects.count() == 6 and GroupMapping.objects.get().group == "buyers"
    assert allowed() == {"part.view", "product.view", "cost.view"}


def test_people_can_do_with_cad_data_what_was_planned_for_them(imported: str) -> None:
    given = RolePrivilege.objects.filter(privilege__startswith="cad.").order_by("privilege")
    rights: dict[str, list[str]] = {}
    for role, privilege in given.values_list("role__name", "privilege"):
        rights.setdefault(role, []).append(privilege)
    # The same as the starting roles of a new installation have.
    assert rights == {
        "Engineer": ["cad.download", "cad.edit"],
        "Librarian": ["cad.download", "cad.edit"],
        "Approver": ["cad.approve", "cad.download"],
    }


def test_parts_and_their_revisions(imported: str) -> None:
    ten = part("1102-001")
    states = [(one.number, one.state) for one in ten.revisions.order_by("number")]
    assert states == [(1, "approved"), (2, "approved")]
    assert ten.current == ten.shown and ten.shown.number == 2
    assert {one.parameter.name: one.shown for one in ten.shown.values.all()} == {
        "Resistance": "10 kΩ",
        "Package": "0603",
    }
    first = ten.revisions.get(number=1)
    assert first.created_by == person("ada") and first.decided_by == person("ben")
    assert first.decision_note == "Looks good" and first.submitted_at and first.decided_at

    returned = part("1102-003").shown
    assert returned.state == State.DRAFT
    assert returned.decided_at is None and returned.decision_note == ""
    given_up = part("1102-004")
    assert given_up.current is None and given_up.shown.state == State.DISCARDED
    assert given_up.shown.decision_note == "Exists already"
    assert given_up.shown.decided_by == person("ada") and given_up.shown.decided_at
    assert part("1102-005").warning == "Do not use, replaced by 1102-001"
    assert part("1102-100").origin == "existing"


def test_mpns_and_their_decisions(imported: str) -> None:
    states = dict(ManufacturerPart.objects.values_list("mpn", "state"))
    assert states == {
        "CRCW0603-10K": "approved",
        "CRCW0603-4K7": "approved",
        "RC0603-10K": "approved",
        "T-100": "approved",
        "ERJ-3EKF1002V": "draft",
        "ERJ-3EKF4701V": "in_review",
        "ERJ-WRONG": "discarded",
        "ERJ-BACK": "draft",
        "ERJ-RETURNED": "draft",
    }
    wrong = ManufacturerPart.objects.get(mpn="ERJ-WRONG")
    assert wrong.decision_note == "Typing error" and wrong.decided_by == person("ada")
    yageo = ManufacturerPart.objects.get(mpn="RC0603-10K")
    assert yageo.status == "last_buy" and str(yageo.last_buy_date) == "2027-06-30"
    assert yageo.status_history.get().source == "PCN 2026-14"


def test_the_mpns_of_parts(imported: str) -> None:
    ten = part("1102-001")
    first, second = ten.revisions.order_by("number")
    together, alone = sorted(listed_uses(ten), key=lambda use: use.manufacturer_part.mpn)
    assert together.decided_with == first
    assert together.decision_note == "Together with 1102-001 revision 1"
    assert alone.decided_with is None and alone.restriction == "Only for prototypes"
    assert uses_decided_with(first) == [together] and uses_decided_with(second) == []

    four = part("1102-002")
    ended = four.uses.get(state=State.DISCARDED)
    assert ended.decision_note == "Too expensive"
    assert ended.decided_with == four.revisions.get(number=1)
    states = sorted(part("1102-005").uses.values_list("state", "decision_note"))
    assert states == [("discarded", "Proposed by mistake"), ("rejected", "Wrong value")]
    assert MpnUse.objects.get(part__kpn="1102-004").state == State.DISCARDED


def test_products_and_pcbs(imported: str) -> None:
    control = Pcb.objects.get(name="Control board")
    states = {(one.name, one.state) for one in control.revisions.all()}
    assert states == {("A", "approved"), ("B", "approved"), ("C", "discarded"), ("C", "in_review")}
    assert control.current and control.current.name == "B" and control.picture
    first = control.revisions.get(name="A")
    assert first.is_replaced and first.created_by == person("ada")
    assert first.decided_by == person("ben") and first.decision_note == "Built 20 pieces"
    assert first.submitted_at is None  # it was released straight from the draft
    assert control.current.lines.get(kpn="1102-001").designators == "R1, R2, R3"
    assert control.current.files.get().name == "gerber.zip"
    assert BomDownload.objects.get().revision == control.current
    power = Pcb.objects.get(name="Power board")
    assert power.current and power.current.state == State.DRAFT

    product = Product.objects.get(name="MV 10")
    assert {tag.name for tag in product.tags.all()} == {"Drives", "Medium voltage"}
    assert product.picture and product.pcbs.get(pcb=control).quantity == 1
    needs = {need.kpn: need.quantity for need in product_needs(product)}
    assert needs["1102-001"] == 3 + 2 + 1.5
    assert where_used("1102-001").on_pcbs and bom_health(product_needs(product)).lines


def test_prices(imported: str) -> None:
    ada = person("ada")
    vishay = ManufacturerPart.objects.get(mpn="CRCW0603-10K")
    (offer,) = offers_for(ada, vishay)
    assert [(one.quantity, float(one.price)) for one in offer.prices] == [(1, 0.01), (1000, 0.004)]
    (listed,) = price_lists(ada)
    assert listed.file_name == "list.csv" and "NOPE-1" in listed.skipped[0]
    assert Offer.objects.exclude(removed_at=None).get().supplier == "Yageo"
    assert Purchase.objects.get(removed_at=None).reference == "PO-1"
    digikey = Provider.objects.get(code="digikey")
    assert not digikey.enabled and digikey.cache_hours == 12
    needs = product_needs(Product.objects.get(name="MV 10"))
    assert calculate(ada, needs, 100).total_for(100).total > 0
    assert ExchangeRate.objects.get().rate == 2  # not replaced by an older one


# --- Approvals go on where they stopped ------------------------------------


def test_the_inbox_is_the_same(imported: str) -> None:
    found = inbox(person("ben"))
    assert {str(item.subject) for item in found.waiting} == {
        "Panasonic ERJ-3EKF4701V",
        "1102-002 revision 2",
        "Example Magnetics T-100 for 1301-004",
        "Control board revision C",
    }
    own = {str(item.subject) for item in inbox(person("ada")).own}
    assert {"1102-003 revision 1", "Power board revision A", "Panasonic ERJ-BACK"} <= own


def test_a_conversation_has_its_comments_and_steps(imported: str) -> None:
    revision = part("1102-002").revisions.get(number=2)
    entries = [
        (one.step, str(one.author), str(one.person or ""), one.text)
        for one in conversation(revision)
    ]
    assert entries == [
        ("submitted", "Ada Example", "", ""),
        ("asked", "Ada Example", "Ben Example", ""),
        ("asked", "Ada Example", "cora", ""),
        ("unasked", "Ada Example", "cora", ""),
        ("asked", "Ada Example", "rescue", ""),
        ("comment", "rescue", "", "Is 0.1% available in 0603?"),
    ]
    assert {str(one) for one in pending(revision)} == {"Ben Example", "rescue"}
    returned = part("1102-003").shown
    move = last_move(returned)
    assert move and (move.step, move.text) == ("returned", "Which power rating?")
    (use,) = uses_decided_with(returned)
    assert [one.text for one in conversation(use)] == ["Same series"]


def test_waiting_work_can_be_decided(imported: str) -> None:
    revision = part("1102-002").revisions.get(number=2)
    assert is_own_work(person("ada"), revision) and not is_own_work(person("ben"), revision)
    approve(person("ben"), revision, revision.version)
    four = part("1102-002")
    assert four.current == revision and listed_uses(four).get().state == State.APPROVED


def test_numbers_go_on(imported: str) -> None:
    ada, resistors = person("ada"), Category.objects.get(code="1102")
    main = Organisation.objects.get()
    assert set(Part.objects.values_list("organisation", flat=True)) == {main.pk}
    assert next_kpn(main, resistors) == "1102-006"
    ranges = {str(one): bool(one.closed_at) for one in NumberReservation.objects.all()}
    assert ranges == {"1102-100 to 1102-120": False, "1301-001 to 1301-003": True}
    resistance = resistors.parameters.get(name="Resistance")
    content = PartContent("Resistor 1k", values={resistance.pk: "1k"})
    assert create_part(ada, main, resistors, content).kpn == "1102-006"


# --- The audit log ---------------------------------------------------------


def test_the_audit_log_speaks_the_new_language(imported: str) -> None:
    known = {kind for area in areas.values() for kind in area.types}
    for event in AuditEvent.objects.all():
        assert event.action in labels and event.entity_type in known, event
    approved = AuditEvent.objects.get(
        action="part_revision.approved", entity_label="1102-001 revision 2"
    )
    assert approved.before == {"description": "Resistor 10k", "notes": "", "revision": 1}
    assert approved.after == {
        "description": "Resistor 10k 1%",
        "notes": "Rated at 70 °C",
        "revision": 2,
    }
    assert (
        approved.snapshot["Resistance"] == "10 kΩ" and "rated at 70" in approved.searchable.lower()
    )
    started = AuditEvent.objects.get(action="pcb_revision.approved", entity_label__endswith="A")
    assert started.snapshot and started.before is started.after is None
    asked = AuditEvent.objects.filter(action="part_revision.asked").earliest("at")
    assert asked.after == {"person": "Ben Example"}


def test_the_dates_are_the_old_ones(imported: str, old_database: str) -> None:
    with psycopg.connect(old_database) as old:
        for table, model, column, new in (
            ("audit_auditevent", AuditEvent, "at", "at"),
            ("parts_part", Part, "created_at", "created_at"),
            ("parts_partrevision", PartRevision, "created_at", "created_at"),
            ("sources_approvedsource", MpnUse, "proposed_at", "created_at"),
            ("products_pcbrevision", PcbRevision, "created_at", "created_at"),
            ("costs_quote", Offer, "created_at", "created_at"),
        ):
            before = dict(old.execute(f"SELECT id, {column} FROM {table}").fetchall())  # noqa: S608
            assert before == dict(model.objects.values_list("pk", new)), table


def test_history_is_protected_again(imported: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled = 'D'")
        assert cursor.fetchone() == (0,)
    with pytest.raises((IntegrityError, InternalError)):
        AuditEvent.objects.all().delete()
