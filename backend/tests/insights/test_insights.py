from decimal import Decimal

import pytest

from partstudio.domain.parts.revisions import stop_using
from partstudio.domain.products.models import Lifecycle
from partstudio.domain.products.pcbs import PcbDetails, create_pcb
from partstudio.domain.products.products import ProductDetails, add_part, add_pcb, create_product
from partstudio.domain.products.usage import Board, needs_of, product_needs
from partstudio.insights.health import HealthTopic, bom_health
from partstudio.insights.search import only_match, search
from partstudio.insights.sustaining import all_used_parts, count_checks_due, parts_at_risk
from partstudio.insights.sustaining import parts_without_mpn as without_mpn
from partstudio.insights.used_parts import used_parts
from tests import world


@pytest.fixture
def drive(ada):
    return create_product(ada, ProductDetails("X-HV-20"))


@pytest.fixture
def approve_mpn(ada, ben):
    """An approved MPN for a part, with a status and RoHS value."""

    def approve_mpn(part, number, maker="Vishay", status="active", rohs="compliant"):
        item = world.approved_mpn(ada, ben, number, maker, status=status, rohs=rohs)
        world.use_mpn(ada, ben, part, item)
        return item

    return approve_mpn


# --- Health ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("mpns", "problems"),
    [
        ([], [("mpn", "problem")]),
        ([{}], [("source", "warning")]),
        ([{}, {"maker": "Yageo"}], []),
        ([{}, {}], [("source", "warning")]),  # one manufacturer
        ([{"status": "obsolete"}], [("lifecycle", "problem")]),
        (
            [{"status": "obsolete"}, {"status": "nrnd", "maker": "Yageo"}],
            [("lifecycle", "problem"), ("source", "warning")],
        ),
        (
            [{}, {"status": "obsolete", "maker": "Yageo"}],
            [("lifecycle", "warning"), ("source", "warning")],
        ),
        (
            [{"rohs": "not_compliant"}, {"rohs": "unknown", "maker": "Yageo"}],
            [("rohs", "problem"), ("rohs", "warning")],
        ),
        ([{"rohs": "exemption"}, {"maker": "Yageo"}], [("rohs", "warning")]),
        ([{"status": ""}, {"maker": "Yageo"}], [("checked", "warning")]),
    ],
)
def test_health_of_a_part(ada, part, approve_mpn, mpns, problems):
    for number, fields in enumerate(mpns):
        approve_mpn(part, f"M{number}", **fields)
    revision = world.new_board(ada, "Control", "A", {part.kpn: 1})
    (line,) = bom_health(needs_of([Board(revision)])).lines
    assert [(problem.topic, problem.level) for problem in line.problems] == problems


def test_health_lists_the_worst_first(ada, resistors, part, approve_mpn):
    approve_mpn(part, "M1")
    draft = world.new_part(ada, resistors, "Draft")
    bom = {part.kpn: 1, draft.kpn: 1, "9001-001": 1}
    result = bom_health(needs_of([Board(world.new_board(ada, "Control", "A", bom))]))
    assert [line.need.kpn for line in result.lines] == [draft.kpn, "9001-001", part.kpn]
    counts = {s.topic: (s.problems, s.warnings, s.unknown) for s in result.summaries}
    assert counts[HealthTopic.NUMBER] == (2, 0, 0) and counts[HealthTopic.MPN] == (1, 0, 0)
    assert counts[HealthTopic.SOURCE] == (0, 1, 2) and counts[HealthTopic.ROHS] == (0, 0, 2)
    assert len(result.problem_lines) == 3


def test_health_warns_against_parts_that_should_not_be_used(ada, part):
    stop_using(ada, part, reason="Too weak")
    needs = needs_of([Board(world.new_board(ada, "Control", "A", {part.kpn: 1}))])
    assert bom_health(needs).lines[0].problems[0].text == "Do not use"


# --- Parts of products -----------------------------------------------------


def test_parts_in_products(ada, ben, resistors, part, drive, approve_mpn):
    approve_mpn(part, "M1")
    other = world.approved_part(ada, ben, resistors, "Heatsink")
    revision = world.new_board(ada, "Control", "A", f"KPN,Qty,Value\n{part.kpn},2,\n9999-1,1,Odd\n")
    add_pcb(ada, drive, revision.pcb, quantity=2)
    add_part(ada, drive, other.kpn, quantity=Decimal("1.5"))
    empty = create_product(ada, ProductDetails("Empty"))
    old = create_product(ada, ProductDetails("Old", Lifecycle.DISCONTINUED))
    add_part(ada, old, other.kpn)

    found = used_parts([drive, empty, old])
    assert [(row.kpn, row.has_mpn, row.pieces) for row in found.parts] == [
        (part.kpn, True, 4),
        (other.kpn, False, Decimal("2.5")),
    ]
    assert found.parts[1].needed_by == [drive]
    assert [(row.kpn, row.description, row.products) for row in found.unknown] == [
        ("9999-1", "Odd", [drive])
    ]
    assert found.without_bom == [empty] and found.drafts == [(drive, revision)]
    assert [row.kpn for row in used_parts([drive], query="heat").parts] == [other.kpn]
    assert len(used_parts([drive], categories=[resistors]).parts) == 2
    assert [need.quantity for need in product_needs(drive)] == [4, 2, Decimal("1.5")]


# --- Sustaining ------------------------------------------------------------


def test_parts_without_an_active_mpn_come_first(ada, ben, resistors):
    parts = [world.approved_part(ada, ben, resistors, f"R{n}") for n in range(3)]
    good, ending = (
        world.approved_mpn(ada, ben, number, status=status)
        for number, status in (("GOOD", "active"), ("ENDING", "nrnd"))
    )
    waiting = world.approved_mpn(ada, ben, "WAITING", status="active")
    for part, item in ((0, good), (0, ending), (1, ending), (2, good)):
        world.use_mpn(ada, ben, parts[part], item)
    from partstudio.domain.parts.avl import propose_mpn

    propose_mpn(ada, parts[1], waiting)  # not approved, so it does not help yet
    result = [(risk.id, risk.active, risk.ending) for risk in parts_at_risk()]
    assert result == [(parts[1].pk, 0, 1), (parts[0].pk, 1, 1)]


def test_parts_that_cannot_be_bought(ada, ben, part, drive, approve_mpn):
    revision = world.new_board(ada, "Control", "A", {part.kpn: 1})
    add_pcb(ada, drive, revision.pcb)
    (row,) = without_mpn(all_used_parts())
    assert (row.kpn, row.needed_by) == (part.kpn, [drive])
    assert count_checks_due() == 0
    approve_mpn(part, "OLD-1", status="")
    assert without_mpn(all_used_parts()) == [] and count_checks_due() == 1


# --- Search ----------------------------------------------------------------


def test_a_clear_match(ada, part, drive, approve_mpn):
    item = approve_mpn(part, "CRCW-0603")
    create_pcb(ada, PcbDetails("X-HV"))

    def meant(text):
        found = only_match(search(ada, text, most=10))
        return found and (found[0], found[1].key)

    assert meant(part.kpn) == ("parts", part.kpn)
    assert meant("crcw 0603") == ("mpns", str(item.pk))  # however it is written
    assert meant("x-hv-20") == ("products", str(drive.pk))
    assert meant("X-HV")[0] == "pcbs"  # the exact name wins over X-HV-20
    assert meant("X-H") is None and meant("") is None
    # An MPN also shows the parts that may use it, but it is the MPN that was meant.
    assert [hits.area for hits in search(ada, "crcw 0603", most=10)] == ["parts", "mpns"]


def test_exact_matches_are_never_hidden(ada, ben, resistors):
    for number in range(12):
        world.new_part(ada, resistors, f"1102-012 is better {number}")
    (hits,) = search(ada, "1102-012", most=3)
    assert hits.total == 12 and len(hits.items) == 3 and hits.items[0].exact


def test_search_shows_only_what_the_person_may_see(ada, make_user, nobody, part):
    create_pcb(ada, PcbDetails("Resistor board"))
    areas = [hits.area for hits in search(ada, "resis", most=5)]
    assert areas == ["parts", "pcbs"]
    parts_only = make_user("p", "part.view")
    assert [hits.area for hits in search(parts_only, "resis", most=5)] == ["parts"]
    assert search(nobody, "resis", most=5) == []
