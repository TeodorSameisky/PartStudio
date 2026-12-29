"""Offers, price lists, costs, purchases, distributors and currencies."""

from dataclasses import replace
from datetime import date

import pytest
from django.utils import timezone

from partstudio.domain.pricing import rates
from partstudio.domain.pricing.models import ExchangeRate, Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found, Meter
from partstudio.domain.products.products import ProductDetails, add_pcb, create_product
from tests import world
from tests.interfaces.api.client import Api

VISHAY = {"supplier": "Vishay", "currency": "EUR"}


# --- Offers ----------------------------------------------------------------


def test_an_offer_for_an_mpn(ada, ben, viewer) -> None:
    item, person = world.approved_mpn(ada, ben), Api(ada)
    address = f"/mpns/{item.pk}/offers"
    prices = [{"quantity": 1, "price": "0,10"}, {"quantity": 1000, "price": "0.02"}]
    (row,) = person.post(address, {**VISHAY, "prices": prices, "reference": "Q-1"})
    assert [(one["quantity"], one["price"]) for one in row["prices"]] == [
        ("1", "0.1"),
        ("1000", "0.02"),
    ]
    assert row["kind"] == "offer" and row["replaced"] is False and row["file_name"] is None
    newer = {**VISHAY, "prices": [{"quantity": 1, "price": "0.09"}]}
    assert [one["replaced"] for one in person.post(address, newer)] == [False, True]
    assert person.get(address) == Api(ben).get(address)
    Api(viewer).get(address, expect=403)
    Api(ben).post(address, newer, expect=403)

    detail = person.get(f"/offers/{row['id']}")
    assert detail["prices"] == 2 and detail["created_by"]["name"] == "ada"
    listed = person.get(f"/offers/{row['id']}/prices")
    assert listed["total"] == 2 and listed["items"][0]["mpn"]["mpn"] == "CRCW0603"
    person.get(f"/offers/{row['id']}/file", expect=404)
    refused = person.post(f"/offers/{row['id']}/remove", expect=422)
    assert list(refused["fields"]) == ["reason"]
    person.post(f"/offers/{row['id']}/remove", {"reason": "Wrong MPN"})
    person.get(f"/offers/{row['id']}", expect=404)
    assert person.get("/suppliers") == ["Vishay"]


def test_wrong_offers(ada, part) -> None:
    person, address = Api(ada), f"/parts/{part.kpn}/offers"
    for change, field in (
        ({"prices": []}, "prices"),
        ({"prices": [{"quantity": 1, "price": "free"}]}, "prices"),
        ({"prices": [{"quantity": 0, "price": "1"}]}, "prices.0.quantity"),
        ({"currency": "XYZ"}, "currency"),
        ({"supplier": " "}, "supplier"),
        ({"valid_until": "2020-01-01"}, "valid_until"),
    ):
        data = {**VISHAY, "prices": [{"quantity": 1, "price": "1"}], **change}
        assert field in person.post(address, data, expect=422)["fields"], change
    assert person.get(address) == []


def test_a_price_list(ada, ben, part) -> None:
    world.approved_mpn(ada, ben)
    text = f"KPN,MPN,Qty,Price\n{part.kpn},,1,2.50\n,CRCW0603,1,0.10\n9999-001,,1,1\n"
    person = Api(ada)
    made = person.upload(
        "/price-lists", text, name="prices.csv", supplier="EMS", currency="EUR", kind="ems"
    )
    assert made["file_name"] == "prices.csv" and made["kind"] == "ems"
    (row,) = person.get("/price-lists")["items"]
    assert (row["mpns"], row["parts"]) == (1, 1)
    detail = person.get(f"/offers/{made['id']}")
    assert len(detail["skipped"]) == 1 and "9999-001" in detail["skipped"][0]
    answer = person.get(f"/offers/{made['id']}/file")
    assert b"".join(answer.streaming_content) == text.encode()
    assert person.get(f"/parts/{part.kpn}/offers")[0]["supplier"] == "EMS"
    broken = person.upload("/price-lists", "a,b\n1,2\n", **VISHAY, expect=422)
    assert broken["code"] == "invalid" and (broken["rows"] or broken["detail"])


# --- Costs -----------------------------------------------------------------


@pytest.fixture
def board(ada, ben, part):
    item = world.approved_mpn(ada, ben)
    world.use_mpn(ada, ben, part, item)
    prices = [{"quantity": 1, "price": "0.10"}, {"quantity": 150, "price": "0.04"}]
    Api(ada).post(f"/mpns/{item.pk}/offers", {**VISHAY, "prices": prices})
    return world.released_board(ada, ben, "Control", "A", {part.kpn: 1, "9999-001": 1})


def test_what_a_board_costs(ada, viewer, board) -> None:
    person, address = Api(ada), f"/pcb-revisions/{board.pk}"
    cost = person.get(f"{address}/cost", units=100)["cost"]
    unknown, line = cost["lines"]  # those without a price come first
    # 150 pieces for 0.04 are cheaper than 100 pieces for 0.10.
    assert (line["need"], line["choices"][0]["amount"], line["choices"][0]["left_over"]) == (
        "100",
        "150",
        "50",
    )
    assert line["choices"][0]["total"] == "6" and line["choices"][0]["mpn"]["mpn"] == "CRCW0603"
    assert unknown["known"] is False and unknown["choices"] == []
    assert [one["units"] for one in cost["totals"]] == [10, 100, 1000, 10_000]
    assert cost["totals"][1] == {"units": 100, "total": "6", "each": "0.06", "missing": 1}
    only_ems = person.get(f"{address}/cost", units=5, source="ems")["cost"]
    assert only_ems["sources"] == ["ems"] and not any(one["choices"] for one in only_ems["lines"])
    assert person.get(f"{address}/cost", units=0, expect=422)["fields"] == {
        "units": ["Enter at least 1."]
    }
    Api(viewer).get(f"{address}/cost", expect=403)


def test_what_was_really_paid(ada, ben, board) -> None:
    person, address = Api(ada), f"/pcb-revisions/{board.pk}"
    data = {"supplier": "EMS", "quantity": 50, "price": "12.50", "currency": "EUR"}
    person.post(f"{address}/purchases", data)
    found = person.get(f"{address}/cost")
    (row,) = found["purchases"]
    assert row["price"] == "12.5" and row["missing"] == 1 and found["can_add_purchase"] is True
    product = create_product(ada, ProductDetails("Drive"))
    add_pcb(ada, product, board.pcb, quantity=2)
    whole = person.get(f"/products/{product.pk}/cost")
    assert whole["boards"][0]["total"] == "25" and whole["boards_total"] == "25"
    assert list(
        person.post(f"{address}/purchases", {**data, "price": "0"}, expect=422)["fields"]
    ) == ["price"]
    Api(ben).post(f"{address}/purchases", data, expect=403)
    person.post(f"/purchases/{row['id']}/remove", {"reason": "Entered twice"})
    assert person.get(f"{address}/cost")["purchases"] == []
    assert person.get(f"/products/{product.pk}/cost")["boards_total"] is None


# --- Distributors ----------------------------------------------------------


@pytest.fixture
def digikey(monkeypatch, boss) -> list[str]:
    """A connected stand-in."""
    asked: list[str] = []
    found = Found("541-10", "https://example.com", 500, "EUR", [(1, "0.09")], maker="Vishay Dale")

    def ask(wanted: object, meter: Meter) -> list[Found]:
        asked.append("digikey")
        meter.used += 1
        return [found]

    for code in ("digikey", "farnell"):  # only the first one is turned on
        connected = replace(CONNECTIONS[code], ask=ask, keys=())
        monkeypatch.setitem(CONNECTIONS, code, connected)
    data = {"enabled": True, "cache_hours": 24, "quota": 3}
    assert Api(boss).put("/price-providers/digikey", data)["enabled"] is True
    return asked


def test_prices_of_distributors(ada, boss, digikey) -> None:
    item, person = world.new_mpn(ada), Api(ada)
    address = f"/mpns/{item.pk}/distributor-prices"
    found = person.get(address)
    assert found["missing"] is True and digikey == []
    found = person.post(address, ask="missing")
    (answer,) = found["answers"]
    (article,) = answer["articles"]
    assert article["sku"] == "541-10" and article["prices"] == [{"quantity": "1", "price": "0.09"}]
    assert article["maker"] == "Vishay Dale" and found["missing"] is False
    person.post(address)
    assert digikey == ["digikey"] and person.get(address)["answers"] == found["answers"]
    assert found["turned_off"] == [] and Api(boss).get(address)["turned_off"] == ["Farnell"]
    person.post(address, ask="all")
    assert digikey == ["digikey"] * 2


def test_settings_of_distributors(ada, boss, digikey) -> None:
    person = Api(boss)
    rows = {row["code"]: row for row in person.get("/price-providers")}
    assert rows["digikey"]["has_keys"] is True and rows["mouser"]["has_keys"] is False
    assert rows["mouser"]["keys"] and rows["mouser"]["portal"].startswith("https://")
    person.post("/price-providers/digikey/check")
    assert digikey == ["digikey"]
    person.post("/price-providers/mouser/check", expect=503)
    data = {"enabled": True, "cache_hours": 1, "quota": None}
    person.put("/price-providers/unknown", data, expect=404)
    Api(ada).post("/price-providers/digikey/check", expect=403)
    assert Provider.objects.get(code="digikey").enabled


def test_the_quota_of_a_distributor(ada, boss, digikey) -> None:
    person, today = Api(boss), str(timezone.localdate())
    rows = {row["code"]: row for row in person.get("/price-providers")}
    row, octopart = rows["digikey"], rows["nexar"]
    assert (row["quota"], row["counted"], row["period"]) == (3, "requests", "day")
    assert (row["used"], row["used_up"], len(row["history"])) == (0, False, 30)
    assert (octopart["quota"], octopart["counted"], octopart["period"]) == (None, "parts", "month")
    assert len(octopart["history"]) == 12 and octopart["history"][-1]["begins"][:7] == today[:7]

    for _ in range(3):
        person.post("/price-providers/digikey/check")
    refused = person.post("/price-providers/digikey/check", expect=503)
    assert "The quota of 3 requests per day is used up." in refused["detail"]
    (row,) = [one for one in person.get("/price-providers") if one["code"] == "digikey"]
    assert (row["used"], row["used_up"]) == (3, True)
    assert row["history"][-1] == {"begins": today, "used": 3}
    prices = Api(ada).post(f"/mpns/{world.new_mpn(ada).pk}/distributor-prices")
    assert "used up" in prices["answers"][0]["error"] and prices["missing"] is False

    data = {"enabled": True, "cache_hours": 24}
    for quota, problem in ((0, "Enter at least 1."), ("many", "Enter a whole number.")):
        refused = person.put("/price-providers/digikey", {**data, "quota": quota}, expect=422)
        assert refused["fields"] == {"quota": [problem]}
    person.put("/price-providers/digikey", data, expect=422)  # leaving it out does not remove it
    assert person.put("/price-providers/digikey", {**data, "quota": None})["quota"] is None


def test_exchange_rates(boss, settings, monkeypatch) -> None:
    person = Api(boss)
    found = person.get("/exchange-rates")
    assert found["base"] == "EUR" and {row["rate"] for row in found["rates"]} == {None}
    monkeypatch.setattr(rates, "refresh", lambda actor: None)
    assert person.post("/exchange-rates/refresh") == found


def test_the_default_currency(ada, boss) -> None:
    ExchangeRate.objects.create(currency="USD", rate="1.1", published_on=date(2026, 12, 21))
    person, usd = Api(boss), {"currency": "USD"}
    Api(ada).put("/default-currency", usd, expect=403)
    person.put("/default-currency", {"currency": "XXX"}, expect=422)
    assert Api(ada).get("/session")["currency"] == "EUR"
    found = person.put("/default-currency", usd)
    assert found == person.get("/exchange-rates") and found["base"] == "USD"
    euro, *others = found["rates"]
    assert euro["currency"] == "EUR" and euro["published_on"] == "2026-12-21"
    assert euro["rate"] == "0.909091" and {row["rate"] for row in others} == {None}
    assert Api(ada).get("/session")["currency"] == "USD"
    (event,) = person.get("/audit-events", area="pricing")["items"]
    assert (event["action"], event["link"]) == ("Settings changed", "/admin/currency")
