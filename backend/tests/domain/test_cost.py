import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module

import pytest
import requests
from django.apps import apps
from django.utils import timezone

from partstudio.core.errors import Conflict, Denied, Invalid, Unavailable
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.pricing import rates
from partstudio.domain.pricing.cost import PriceSource, calculate
from partstudio.domain.pricing.distributors import configure, get_prices
from partstudio.domain.pricing.models import ExchangeRate, Offer, Provider, Purchase
from partstudio.domain.pricing.offers import remove_offer
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found
from partstudio.domain.pricing.purchases import (
    PurchaseDetails,
    add_purchase,
    compare_purchases,
    last_purchases,
    remove_purchase,
)
from partstudio.domain.products.usage import Board, needs_of
from partstudio.platform.audit.models import AuditEvent
from tests import world
from tests.domain.test_offers import offer, price_list


@pytest.fixture(autouse=True)
def euro(settings):
    settings.COST_CURRENCY = "EUR"


@pytest.fixture
def parts(ada, ben, resistors):
    return [world.approved_part(ada, ben, resistors, f"Resistor {n}") for n in range(2)]


@pytest.fixture
def items(ada, ben, parts):
    """An approved MPN for each part."""
    found = [world.approved_mpn(ada, ben, number) for number in ("CRCW0603", "RC0603")]
    for part, item in zip(parts, found, strict=True):
        world.use_mpn(ada, ben, part, item)
    return found


@pytest.fixture
def board(ada, parts):
    return world.new_board(ada, "Control", "A", {"1102-001": 2, "1102-002": 1})


def cost(user, revision, units=100, **options):
    return calculate(user, needs_of([Board(revision)]), units, **options)


def line_of(found, kpn="1102-001"):
    return next(line for line in found.lines if line.need.kpn == kpn)


# --- Choosing the cheapest price -------------------------------------------


def test_the_cheapest_price_wins_from_all_sources(ada, boss, items, board, monkeypatch):
    offer(ada, items[0], (1, "0.10"), (1000, "0.05"))
    price_list(ada, "KPN,Price\n1102-001,0.08\n1102-002,2\n")
    found = [Found("x", "", 1, "EUR", [(1, "0.07")])]
    stand_in = replace(CONNECTIONS["digikey"], ask=lambda wanted, meter: found, keys=())
    monkeypatch.setitem(CONNECTIONS, "digikey", stand_in)
    digikey = Provider.objects.get(code="digikey")
    configure(boss, digikey, enabled=True, cache_hours=24, quota=None)
    get_prices(ada, items[0], ask="all")

    result = cost(ada, board, 100)
    sources = [way.option.source for way in line_of(result).choices]
    assert sources == [PriceSource.DISTRIBUTOR, PriceSource.EMS, PriceSource.OFFER]
    assert result.total_for(100).total == 214  # 200 × 0.07 + 100 × 2
    assert result.total_for(100).each == Decimal("2.14")
    best = line_of(cost(ada, board, 500)).best
    assert best.option.source == PriceSource.OFFER  # 1000 pieces at 0.05
    only_ems = cost(ada, board, 100, sources=(PriceSource.EMS,))
    assert only_ems.total_for(100).total == 216

    ManufacturerPart.objects.filter(pk=items[0].pk).update(custom_made=True)
    sources = [way.option.source for way in line_of(cost(ada, board, 100)).choices]
    assert PriceSource.DISTRIBUTOR not in sources


def test_buying_more_can_be_cheaper(ada, items, board):
    offer(ada, items[0], (1, "1"), (250, "0.10"))
    best = line_of(cost(ada, board, 100)).best
    assert (best.need, best.amount, best.total) == (200, 250, 25)
    best = line_of(cost(ada, board, 10)).best
    assert (best.need, best.amount, best.total) == (20, 20, 20)


def test_missing_prices_are_counted(ada, items, board):
    offer(ada, items[0], (1, "1"))
    found = cost(ada, board, 1)
    assert found.total_for(1).missing == 1 and found.lines[0].best is None


def test_only_approved_mpns_count(ada, ben, parts, board):
    item = world.approved_mpn(ada, ben, "NEW")
    propose_mpn(ada, parts[0], item)
    offer(ada, item, (1, "1"))
    assert cost(ada, board).total_for(1).missing == 2


def test_an_expired_offer_is_the_last_resort(ada, items, board):
    today = timezone.localdate()
    old, past = today - timedelta(days=90), today - timedelta(days=1)
    offer(ada, items[0], (1, "0.50"), offered_on=old)
    offer(ada, items[0], (1, "0.02"), supplier="Other", offered_on=old, valid_until=past)
    offer(ada, items[1], (1, "3"), offered_on=old, valid_until=past)
    found = cost(ada, board, 1)
    assert line_of(found).best.price == Decimal("0.50") and found.expired == 1
    remove_offer(ada, line_of(found).best.option.offer, reason="Typo")
    assert line_of(cost(ada, board, 1)).best.price == Decimal("0.02")


def test_a_product_buys_shared_parts_together(ada, items, board):
    other = world.new_board(ada, "Power", "A", "KPN,Qty\n1102-001,3\n,1\n")
    offer(ada, items[0], (1, "1"), (70, "0.5"))
    found = calculate(ada, needs_of([Board(board), Board(other, 2)]), 10)
    line = line_of(found)
    assert line.need.quantity == 8 and line.best.total == 40  # 80 pieces reach the lower price
    assert [line.need.kpn for line in found.lines if not line.best] == ["1102-002", ""]


def test_costs_need_a_privilege(viewer, board):
    with pytest.raises(Denied):
        cost(viewer, board)


# --- Exchange rates --------------------------------------------------------


class Bank:
    """Stands in for the Frankfurter API. `rows` is its answer, or nothing for an error."""

    rows: object = [{"date": "2026-12-21", "base": "EUR", "quote": "USD", "rate": 1.1}]

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, str]]] = []

    def get(self, url, *, params, **options):
        self.asked.append((url, params))
        answer = requests.Response()
        answer.status_code = 200 if self.rows is not None else 503
        answer._content = json.dumps(self.rows).encode()
        return answer


@pytest.fixture
def bank(settings, monkeypatch):
    settings.EXCHANGE_RATES_URL = "https://rates.example"
    found = Bank()
    monkeypatch.setattr(rates.requests, "get", found.get)
    return found


def test_prices_in_another_currency_need_a_rate(ada, items, board):
    offer(ada, items[0], (1, "1.10"), currency="USD")
    found = cost(ada, board, 1)
    assert found.total_for(1).missing == 2 and found.no_rate == ["USD"]
    ExchangeRate.objects.create(currency="USD", rate="1.1", published_on=date(2026, 12, 21))
    found = cost(ada, board, 1)
    assert found.total_for(1).total == 2 and not found.no_rate


def test_the_job_fetches_the_rates(db, bank):
    assert rates.update_rates() == 1
    [(url, sent)] = bank.asked
    assert url == "https://rates.example/v2/rates"
    assert sent == {"providers": "ecb", "base": "EUR", "quotes": "USD,GBP,CHF,CNY,JPY"}
    rate = ExchangeRate.objects.get()
    assert (rate.rate, rate.published_on) == (Decimal("1.1"), date(2026, 12, 21))


@pytest.mark.parametrize(
    "rows",
    [
        None,
        [],
        {"message": "not found"},
        [{"date": "2026-12-22", "base": "USD", "quote": "USD", "rate": 1}],
        [{"date": "2026-12-22", "base": "EUR", "quote": "USD", "rate": 0}],
        [{"date": "2026-12-22", "base": "EUR", "quote": "USD", "rate": float("nan")}],
        [{"date": "soon", "base": "EUR", "quote": "USD", "rate": 1}],
    ],
)
def test_a_bad_answer_keeps_the_last_rates(boss, bank, rows):
    rates.refresh(boss)
    bank.rows = rows
    with pytest.raises(Unavailable):
        rates.refresh(boss)
    assert rates.exchange_rates("EUR") == {"EUR": 1, "USD": Decimal("1.1")}


def test_old_rates_are_marked(boss, ada, bank):
    with pytest.raises(Denied):
        rates.refresh(ada)
    rates.refresh(boss)
    today = timezone.localdate()
    ExchangeRate.objects.update(published_on=today)
    assert not rates.foreign_rates("EUR")["USD"].old
    ExchangeRate.objects.create(currency="GBP", rate="0.88", published_on=date(2026, 1, 1))
    found = rates.foreign_rates("USD")  # what a dollar buys, from two published rates
    assert found["GBP"].rate == Decimal("0.8") and found["GBP"].old
    assert found["EUR"].published_on == today and not found["EUR"].old
    assert set(found) == {"EUR", "GBP"}


def test_the_company_can_choose_another_currency(ada, boss, items, board, bank):
    offer(ada, items[0], (1, "1"))
    offer(ada, items[1], (1, "2.20"), currency="USD")
    rates.refresh(boss)
    found = cost(ada, board, 1)
    assert (found.currency, found.total_for(1).total) == ("EUR", 4)  # 2 × 1 + 2.20 ÷ 1.1

    with pytest.raises(Denied):
        rates.choose_currency(ada, "USD")
    rates.choose_currency(boss, "USD")
    found = cost(ada, board, 1)
    assert found.currency == "USD" and round(found.total_for(1).total, 8) == Decimal("4.4")
    event = AuditEvent.objects.get(action="cost_settings.changed")
    assert (event.before, event.after) == ({"currency": "EUR"}, {"currency": "USD"})

    rates.choose_currency(boss, "CHF")  # its rate is not known
    found = cost(ada, board, 1)
    assert found.total_for(1).missing == 2 and found.no_rate == ["EUR", "USD"]


def test_rates_for_another_currency_were_converted(db, settings):
    """Before the company could choose its currency, the rates were for COST_CURRENCY."""
    migration = import_module("partstudio.domain.pricing.migrations.0004_currency")
    today = timezone.localdate()
    settings.COST_CURRENCY = "USD"
    ExchangeRate.objects.create(currency="GBP", rate="0.75", published_on=today)
    ExchangeRate.objects.create(currency="EUR", rate="0.8", published_on=today)
    migration.against_the_euro(apps, None)
    assert dict(ExchangeRate.objects.values_list("currency", "rate")) == {
        "GBP": Decimal("0.9375"),
        "USD": Decimal("1.25"),
    }
    migration.against_the_euro(apps, None)  # without the euro there is nothing to go by
    assert not ExchangeRate.objects.exists()


# --- What was really paid --------------------------------------------------


def buy(actor, revision, price, quantity=100):
    return add_purchase(actor, revision, PurchaseDetails("EMS", quantity, Decimal(price), "EUR"))


def test_purchases_are_compared_with_the_parts(ada, ben, viewer, items, board):
    with pytest.raises(Conflict, match="Release"):
        buy(ada, board, "9")
    board = world.approve_it(ada, ben, board)
    with pytest.raises(Denied):
        buy(viewer, board, "9")
    with pytest.raises(Invalid):
        buy(ada, board, "0")
    purchase = buy(ada, board, "9.5")
    offer(ada, items[0], (1, "1"))
    (row,) = compare_purchases(ada, board, cost(ada, board))
    assert row.missing == 1 and row.difference is None
    offer(ada, items[1], (1, "1"), (100, "0.5"))
    (row,) = compare_purchases(ada, board, cost(ada, board, 1))  # uses the 100 that were ordered
    assert (row.parts, row.difference) == (Decimal("2.5"), 7)
    (paid,) = last_purchases(ada, [Board(board, 2)], cost(ada, board))
    assert (paid.purchase, paid.total) == (purchase, 19)
    remove_purchase(ada, purchase, reason="Typo")
    assert not compare_purchases(ada, board, cost(ada, board)) and Purchase.objects.exists()
    assert Offer.objects.count() == 2
