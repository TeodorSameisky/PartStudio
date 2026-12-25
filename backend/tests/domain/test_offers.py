from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from partstudio.core.errors import Denied, Invalid
from partstudio.domain.pricing.models import Offer, OfferKind, OfferPrice
from partstudio.domain.pricing.offers import (
    OfferDetails,
    add_offer,
    covered,
    import_price_list,
    known_suppliers,
    offers_for,
    price_lists,
    remove_offer,
)
from partstudio.domain.pricing.price_text import NotAPrice, PriceFormat, read_breaks, read_price
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import Role
from tests import world


@pytest.fixture
def item(ada):
    return world.new_mpn(ada)


def offer(actor, target, *prices, supplier="Vishay", currency="EUR", per=1, **details):
    details = OfferDetails(supplier, currency, **details)
    return add_offer(actor, target, details, prices=prices, per=per)


def price_list(actor, text, **options):
    details = OfferDetails("EMS", "EUR", OfferKind.EMS)
    return import_price_list(actor, details, name="prices.csv", upload=world.file(text), **options)


# --- Reading prices --------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "comma", "value"),
    [
        ("0.012", False, "0.012"),
        ("0,012", True, "0.012"),
        ("1.234,50 €", True, "1234.50"),
        ("EUR 1,234.5", False, "1234.5"),
        ("1,234", True, "1.234"),
    ],
)
def test_prices_are_read(text, comma, value):
    assert read_price(text, PriceFormat("EUR", comma)) == Decimal(value)


@pytest.mark.parametrize(
    "text", ["", "0", "-1", "abc", "1.2.3", "$1", "0,012", "1,234", "1e5", "1,23.4"]
)
def test_unclear_prices_are_refused(text):
    with pytest.raises(NotAPrice):
        read_price(text, PriceFormat("EUR"))


def test_typed_price_breaks():
    euro = PriceFormat("EUR")
    typed = [(1, "0,09"), (1000, "0.012")]
    assert read_breaks(typed, euro) == {1: Decimal("0.09"), 1000: Decimal("0.012")}
    assert read_breaks([(1, "12")], PriceFormat("EUR", per=1000)) == {1: Decimal("0.012")}
    for wrong in ([], [(1, "2"), (1, "3")], [(0, "1")], [(1, "x")]):
        with pytest.raises(NotAPrice):
            read_breaks(wrong, euro)


# --- Offers ----------------------------------------------------------------


def test_an_offer_for_an_mpn(ada, item):
    made = offer(ada, item, (1, "0.09"), (100, "0.012"), reference="Q-1")
    assert [(p.quantity, p.price) for p in made.prices.all()] == [
        (1, Decimal("0.09")),
        (100, Decimal("0.012")),
    ]
    event = AuditEvent.objects.get(action="offer.added")
    assert event.after["offer_number"] == "Q-1" and "0.09" not in str(event.after)
    for wrong in ({"offered_on": date(2026, 1, 2), "valid_until": date(2026, 1, 1)},
                  {"supplier": "--"}, {"currency": "XXX"}):  # fmt: skip
        with pytest.raises(Invalid):
            offer(ada, item, (1, "1"), **wrong)
    with pytest.raises(Invalid) as error:
        offer(ada, item, (1, "x"))
    assert list(error.value.fields) == ["prices"]
    assert Offer.objects.count() == 1


def test_a_newer_offer_replaces_the_earlier_one(ada, item):
    old = timezone.localdate() - timedelta(days=90)
    offer(ada, item, (1, "0.01"), offered_on=old)
    newer = offer(ada, item, (1, "0.50"))
    offer(ada, item, (1, "0.50"), supplier="Other", offered_on=old)
    found = [(row.offer.supplier, row.replaced) for row in offers_for(ada, item)]
    assert found == [("Vishay", False), ("Other", False), ("Vishay", True)]
    with pytest.raises(Invalid, match="why"):
        remove_offer(ada, newer, reason=" ")
    remove_offer(ada, newer, reason="Typo")
    assert [row.replaced for row in offers_for(ada, item)] == [False, False]


def test_the_database_keeps_offers(ada, item, part):
    made = offer(ada, item, (1, "1"))
    for targets in ({}, {"part": part, "manufacturer_part": item}):
        with pytest.raises(DatabaseError), transaction.atomic():
            OfferPrice.objects.create(offer=made, quantity=5, price=1, **targets)
    for change in (
        lambda: OfferPrice.objects.update(price=2),
        lambda: OfferPrice.objects.all().delete(),
        lambda: Offer.objects.all().delete(),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()


def test_privileges(viewer, item):
    with pytest.raises(Denied):
        offer(viewer, item, (1, "1"))
    with pytest.raises(Denied):
        price_list(viewer, "KPN,Price\n1102-001,1\n")
    with pytest.raises(Denied):
        offers_for(viewer, item)
    granted = Role.objects.filter(granted__privilege="cost.view").values_list("name", flat=True)
    assert "Viewer" not in granted and "Engineer" in granted


# --- Price lists -----------------------------------------------------------


def test_a_price_list_goes_to_mpn_or_kpn(ada, ben, resistors):
    for number in range(3):
        world.approved_part(ada, ben, resistors, f"Resistor {number}")
    world.new_mpn(ada, "CRCW0603", "Vishay")
    made = price_list(
        ada,
        "Price list 2027;;;;;\nKPN;MPN;Manufacturer;Ab Menge;Preis;Per\n"
        "1102-001;;;1;0,50;\n1102-001;;;100;40;100\n"
        "1102-002;crcw-0603;vishay;1;0,09;\n"
        "1102-003;;;1;;\n;UNKNOWN;;1;1;\n9999-001;;;1;1;\n",
        decimal_comma=True,
    )
    stored = {(str(p.part or p.manufacturer_part), p.quantity): p.price for p in made.prices.all()}
    assert stored == {
        ("1102-001", 1): Decimal("0.5"),
        ("1102-001", 100): Decimal("0.4"),
        ("Vishay CRCW0603", 1): Decimal("0.09"),
    }
    assert len(made.skipped) == 3
    assert "Row 7: MPN UNKNOWN is not in PartStudio." in made.skipped
    assert "1 row without a price." in made.skipped
    assert list(price_lists(ada)) == [made] and covered([made]) == {made.pk: (1, 1)}
    assert known_suppliers() == ["EMS"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("KPN,Qty\n1102-001,1\n", "No heading"),
        ("KPN,Price\n1102-001,abc\n", "Row 2"),
        ("KPN,Price,Currency\n1102-001,1,USD\n", "the currency is USD"),
        ("KPN,Price\n1102-001,1\n1102-001,2\n", "two prices"),
        ("KPN,Price\n9999-001,1\n", "No row belongs"),
        ("KPN,Price,Quantity\n1102-001,1,1.5\n", "whole quantity"),
    ],
)
def test_problems_in_a_price_list_store_nothing(ada, part, text, problem):
    with pytest.raises(Invalid) as error:
        price_list(ada, text)
    assert problem in " ".join([error.value.message, *error.value.rows])
    assert not Offer.objects.exists()
