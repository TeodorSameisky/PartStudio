import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
import requests
from django.core.cache import cache as django_cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role
from audit.models import AuditEvent
from costs import rates, services
from costs.calculate import DISTRIBUTOR, calculate, lines_of, money
from costs.models import ExchangeRate, Purchase, Quote, QuotePrice
from costs.paid import compare_purchases
from costs.price_file import NotAPrice, read_breaks, read_price
from parts.models import Category
from parts.services import create_part
from prices import services as cache
from prices.models import Provider
from prices.providers import CONNECTIONS
from products import services as products
from sources import services as sources
from tests.helpers import ready, use


@pytest.fixture(autouse=True)
def storage(settings, tmp_path):
    settings.COST_CURRENCY = "EUR"
    settings.STORAGES = {
        **settings.STORAGES,
        "blobs": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": tmp_path, "allow_overwrite": True},
        },
    }


@pytest.fixture
def ada(make_user):
    return make_user(
        "ada",
        *("part.view", "part.draft", "source.draft", "product.view", "product.edit"),
        *("product.release", "cost.view", "cost.edit", "price.manage"),
    )


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "source.approve", "product.view")


@pytest.fixture
def parts(ada):
    category = Category.objects.create(code="1102", name="Resistors")
    return [create_part(ada, category, description=f"Resistor {n}") for n in range(3)]


@pytest.fixture
def items(ada, ben, parts):
    """An approved MPN for each of the first two parts."""
    found = []
    for part, number in zip(parts, ("CRCW0603", "RC0603"), strict=False):
        item = sources.create_mpn(ada, manufacturer="Vishay", mpn=number, confirmed=True)
        use(ada, ben, part, item)
        found.append(item)
    return found


@pytest.fixture
def board(ada, parts):
    return make_board(ada, "Control", "1102-001,2\n1102-002,1\n")


def make_board(ada, name, bom):
    pcb = products.create_pcb(ada, name=name)
    revision = products.start_pcb_revision(ada, pcb, name="A")
    file = SimpleUploadedFile("bom.csv", f"KPN,Qty\n{bom}".encode())
    return products.upload_bom(ada, revision, file)


def offer(actor, target, prices, supplier="Vishay", **fields):
    return services.add_offer(actor, target, supplier=supplier, prices=prices, **fields)


def price_list(actor, text, **fields):
    upload = SimpleUploadedFile("prices.csv", text.encode())
    return services.import_price_list(actor, upload=upload, supplier="EMS", kind="ems", **fields)


def cost(revision, units=100, **options):
    return calculate(lines_of([(revision, 1)]), units, **options)


# --- Reading prices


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
    assert read_price(text, "EUR", comma) == Decimal(value)


@pytest.mark.parametrize(
    "text", ["", "0", "-1", "abc", "1.2.3", "$1", "0,012", "1,234", "1e5", "1,23.4"]
)
def test_unclear_prices_are_refused(text):
    with pytest.raises(NotAPrice):
        read_price(text, "EUR")


def test_typed_price_breaks():
    assert read_breaks("1: 0,09\n\n1000: 0.012", "EUR") == {
        1: Decimal("0.09"),
        1000: Decimal("0.012"),
    }
    assert read_breaks("12", "EUR", per=1000) == {1: Decimal("0.012")}
    for wrong in ("", "1: 2\n1: 3", "0: 1", "1.5: 1", "ten: 1"):
        with pytest.raises(NotAPrice):
            read_breaks(wrong, "EUR")


# --- Storing offers


def test_offer_for_an_mpn(ada, items):
    quote = offer(ada, items[0], "1: 0.09\n100: 0.012", reference="Q-1")
    assert [(p.quantity, p.price) for p in quote.prices.all()] == [
        (1, Decimal("0.09")),
        (100, Decimal("0.012")),
    ]
    event = AuditEvent.objects.get(action="quote.added")
    assert event.after["offer_number"] == "Q-1" and "0.09" not in str(event.after)
    with pytest.raises(ValidationError):
        offer(ada, items[0], "1: 1", valid_until=date(2020, 1, 1))
    with pytest.raises(ValidationError):
        offer(ada, items[0], "1: 1", supplier="--")


def test_price_belongs_to_exactly_one_target(ada, items, parts):
    quote = offer(ada, items[0], "1: 1")
    for targets in ({}, {"part": parts[0], "manufacturer_part": items[0]}):
        with pytest.raises(DatabaseError), transaction.atomic():
            QuotePrice.objects.create(quote=quote, quantity=5, price=1, **targets)


def test_privileges(ada, ben, items, board):
    with pytest.raises(PermissionDenied):
        offer(ben, items[0], "1: 1")
    with pytest.raises(PermissionDenied):
        price_list(ben, "KPN,Price\n1102-001,1\n")
    with pytest.raises(PermissionDenied):
        rates.refresh(ben)
    assert services.offers_for(ben, items[0]) is None
    granted = Role.objects.filter(granted__privilege="cost.view").values_list("name", flat=True)
    assert "Viewer" not in granted and "Engineer" in granted


def test_price_list_goes_to_mpn_or_kpn(ada, items, parts):
    quote = price_list(
        ada,
        "Price list 2027;;;;;\nKPN;MPN;Manufacturer;Ab Menge;Preis;Per\n"
        "1102-001;;;1;0,50;\n1102-001;;;100;40;100\n"
        "1102-002;crcw-0603;vishay;1;0,09;\n"
        "1102-003;;;1;;\n;UNKNOWN;;1;1;\n9999-001;;;1;1;\n",
        comma=True,
    )
    stored = {(str(p.part or p.manufacturer_part), p.quantity): p.price for p in quote.prices.all()}
    assert stored == {
        ("1102-001", 1): Decimal("0.5"),
        ("1102-001", 100): Decimal("0.4"),
        ("Vishay CRCW0603", 1): Decimal("0.09"),
    }
    assert len(quote.skipped) == 3
    assert "Row 7: MPN UNKNOWN is not in PartStudio." in quote.skipped
    assert "1 row without a price." in quote.skipped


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
def test_price_list_problems_store_nothing(ada, parts, text, problem):
    with pytest.raises(ValidationError, match=problem):
        price_list(ada, text)
    assert not Quote.objects.exists()


# --- Calculating


def test_cheapest_price_wins_from_all_sources(ada, items, parts, board, monkeypatch):
    offer(ada, items[0], "1: 0.10\n1000: 0.05")
    price_list(ada, "KPN,Price\n1102-001,0.08\n1102-002,2\n")
    monkeypatch.setitem(
        CONNECTIONS,
        "digikey",
        lambda item: [{"sku": "x", "url": "", "stock": 1, "currency": "EUR",
                       "breaks": [[1, "0.07"]]}],
    )  # fmt: skip
    cache.configure(ada, Provider.objects.get(code="digikey"), enabled=True, cache_hours=24)
    cache.get_prices(ada, items[0], ask="all")

    found = cost(board, 100)
    line = next(line for line in found.lines if line.kpn == "1102-001")
    assert [way.offer.source for way in line.choices] == [DISTRIBUTOR, "ems", "offer"]
    assert found.total.total == Decimal("214")  # 200 × 0.07 + 100 × 2
    assert cost(board, 500).lines[1].best.offer.source == "offer"  # 1000 pieces at 0.05
    only_ems = cost(board, 100, sources=("ems",))
    assert only_ems.total.total == Decimal("216")

    type(items[0]).objects.filter(pk=items[0].pk).update(custom_made=True)
    line = next(line for line in cost(board, 100).lines if line.kpn == "1102-001")
    assert DISTRIBUTOR not in [way.offer.source for way in line.choices]


def test_buying_more_can_be_cheaper(ada, items, parts, board):
    offer(ada, items[0], "1: 1\n250: 0.10")
    line = next(line for line in cost(board, 100).lines if line.kpn == "1102-001")
    assert (line.best.amount, line.best.total, line.best.surplus) == (250, 25, "50")
    line = next(line for line in cost(board, 10).lines if line.kpn == "1102-001")
    assert (line.best.amount, line.best.total, line.best.surplus) == (20, 20, "")


def test_missing_prices_are_counted(ada, items, board):
    offer(ada, items[0], "1: 1")
    found = cost(board, 1)
    assert found.total.missing == 1 and found.lines[0].missing == "No price"


def test_only_approved_mpns_count(ada, parts, board):
    item = sources.create_mpn(ada, manufacturer="Yageo", mpn="NEW", confirmed=True)
    sources.propose_source(ada, parts[0], ready(item))
    offer(ada, item, "1: 1")
    assert cost(board).total.missing == 2


def test_newer_offer_replaces_and_expired_is_the_last_resort(ada, items, board):
    today = timezone.localdate()
    old, past = today - timedelta(days=90), today - timedelta(days=1)
    offer(ada, items[0], "1: 0.01", quoted_on=old)
    offer(ada, items[0], "1: 0.50")
    assert [r["replaced"] for r in services.offers_for(ada, items[0])] == [False, True]
    offer(ada, items[0], "1: 0.02", supplier="Other", quoted_on=old, valid_until=past)
    offer(ada, items[1], "1: 3", quoted_on=old, valid_until=past)
    found = cost(board, 1)
    first = next(line for line in found.lines if line.kpn == "1102-001")
    assert first.best.price == Decimal("0.50") and found.expired == 1
    quote = first.best.offer.quote
    with pytest.raises(ValidationError):
        services.remove_quote(ada, quote, reason=" ")
    services.remove_quote(ada, quote, reason="Typo")
    first = next(line for line in cost(board, 1).lines if line.kpn == "1102-001")
    assert first.best.price == Decimal("0.01")


@pytest.fixture
def bank(settings, monkeypatch):
    """Stands in for the Frankfurter API. `bank.rows` is its answer, or an error."""
    settings.EXCHANGE_RATES_URL = "https://rates.example"
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    django_cache.clear()

    class Bank:
        rows = [{"date": "2026-12-21", "base": "EUR", "quote": "USD", "rate": 1.1}]
        asked = []

        def get(self, url, *, params, **options):
            self.asked = [*self.asked, (url, params)]
            answer = requests.Response()
            answer.status_code = 200 if self.rows is not None else 503
            answer._content = json.dumps(self.rows).encode()
            return answer

    found = Bank()
    monkeypatch.setattr(rates.requests, "get", found.get)
    return found


def test_exchange_rates(ada, items, board):
    offer(ada, items[0], "1: 1.10", currency="USD")
    found = cost(board, 1)
    assert found.total.missing == 2 and found.no_rate == ["USD"]
    ExchangeRate.objects.create(
        currency="USD", rate=Decimal("1.1"), published_on=date(2026, 12, 21)
    )
    found = cost(board, 1)
    assert found.total.total == 2 and not found.no_rate


def test_exchange_rates_are_fetched_once(ada, items, board, bank):
    offer(ada, items[0], "1: 1.10", currency="USD")
    assert cost(board, 1).total.total == 2
    assert cost(board, 1).total.total == 2
    [(url, sent)] = bank.asked
    assert url == "https://rates.example/v2/rates"
    assert sent == {"providers": "ecb", "base": "EUR", "quotes": "USD,GBP,CHF,CNY,JPY"}
    assert ExchangeRate.objects.get().published_on == date(2026, 12, 21)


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
def test_a_bad_answer_keeps_the_last_rates(ada, bank, rows):
    rates.refresh(ada)
    bank.rows = rows
    django_cache.clear()
    assert rates.exchange_rates()["USD"] == Decimal("1.1")
    rates.exchange_rates()
    assert len(bank.asked) == 2  # does not ask again right after an error
    with pytest.raises(rates.RatesError):
        rates.refresh(ada)


def test_product_buys_shared_parts_together(ada, items, board):
    other = make_board(ada, "Power", "1102-001,3\n,1\n")
    offer(ada, items[0], "1: 1\n70: 0.5")
    found = calculate(lines_of([(board, 1), (other, 2)]), 10)
    line = next(line for line in found.lines if line.kpn == "1102-001")
    assert line.quantity == 8 and line.best.total == 40  # 80 pieces reach the lower price
    assert [line.missing for line in found.lines if not line.best] == [
        "No price",
        "No part number",
    ]


def test_money():
    assert money(Decimal("1234.5")) == "1,234.50"
    assert money(Decimal("0.0123"), 6) == "0.0123"
    assert money(Decimal("2"), 6) == "2.00"


# --- What was really paid


def buy(actor, revision, price, quantity=100, **fields):
    return services.add_purchase(
        actor, revision, supplier="EMS", quantity=quantity, price=Decimal(price), **fields
    )


def test_purchases_are_compared_with_the_parts(ada, ben, items, board, make_user):
    with pytest.raises(ValidationError, match="Release"):
        buy(ada, board, "9")
    board = products.release(make_user("releaser", "product.release"), board, board.version)
    with pytest.raises(PermissionDenied):
        buy(ben, board, "9")
    with pytest.raises(ValidationError):
        buy(ada, board, "0")
    purchase = buy(ada, board, "9.5")
    offer(ada, items[0], "1: 1")
    (row,) = compare_purchases(board, cost(board))
    assert row["missing"] == 1 and row["shown_difference"] == ""
    offer(ada, items[1], "1: 1\n100: 0.5")
    (row,) = compare_purchases(board, cost(board, 1))  # uses the 100 that were ordered
    assert (row["shown_parts"], row["shown_difference"]) == ("2.50", "7.00")
    services.remove_purchase(ada, purchase, reason="Typo")
    assert not compare_purchases(board, cost(board)) and Purchase.objects.exists()


# --- Pages


def test_whole_path_through_the_pages(client, ada, items, parts, board, make_user):
    client.force_login(ada)
    mpn_page = reverse("mpn_detail", args=[items[0].pk])
    assert "No offer has been stored" in client.get(mpn_page).content.decode()
    data = {
        "kind": "offer",
        "supplier": "Vishay",
        "quoted_on": "2026-12-01",
        "currency": "EUR",
        "per": 1,
    }
    url = reverse("mpn_offer_new", args=[items[0].pk])
    assert "is not a price" in client.post(url, {**data, "prices": "1: x"}).content.decode()
    assert client.post(url, {**data, "prices": "1: 0,09"})["Location"] == mpn_page
    assert "0.09 EUR" in client.get(mpn_page).content.decode()

    file = SimpleUploadedFile("ems.csv", b"KPN,Price\n1102-002,2.5\n1102-9,1\n")
    listed = {**data, "kind": "ems", "supplier": "EMS", "comma": "point", "upload": file}
    page = client.post(reverse("price_list_new"), listed)["Location"]
    shown = client.get(page).content.decode()
    assert "2.5 EUR" in shown and "KPN 1102-9 is not in PartStudio" in shown
    quote = Quote.objects.get(kind="ems")
    sent = client.get(reverse("quote_file", args=[quote.pk]))
    assert b"1102-002" in b"".join(sent.streaming_content)
    assert "2.5 EUR" in client.get("/parts/1102-002/").content.decode()
    assert "1 KPN" in client.get(reverse("sustaining")).content.decode()

    cost_page = reverse("pcb_cost", args=[board.pk])
    shown = client.get(cost_page, {"units": 10}).content.decode()
    assert "26.80 EUR" in shown and "2.68 EUR" in shown  # 20 × 0.09 + 10 × 2.5
    assert "must be released first" in shown
    assert "Enter a whole quantity" in client.get(cost_page, {"units": "x"}).content.decode()

    products.release(make_user("releaser", "product.release"), board, board.version)
    board.refresh_from_db()
    order = {
        "supplier": "EMS",
        "ordered_on": "2026-12-10",
        "quantity": 10,
        "price": "5",
        "currency": "EUR",
    }
    assert client.post(reverse("purchase_new", args=[board.pk]), order)["Location"] == cost_page
    assert "2.32 EUR" in client.get(cost_page).content.decode()

    product = products.create_product(ada, name="X-10")
    products.add_pcb(ada, product, board.pcb, quantity=2)
    shown = client.get(reverse("product_cost", args=[product.pk])).content.decode()
    assert "10.00 EUR" in shown


def test_price_lists_belong_to_sustaining(client, ada, ben, items, parts):
    for supplier, day in (("Middle", 10), ("Oldest", 1), ("Newest", 20)):
        upload = SimpleUploadedFile("list.csv", b"KPN,Price\n1102-001,1\n")
        fields = {"kind": "ems", "quoted_on": date(2026, 12, day)}
        services.import_price_list(ada, upload=upload, supplier=supplier, **fields)
    single = offer(ada, items[0], "1: 1", supplier="Single offer")
    client.force_login(ada)
    url = reverse("sustaining")
    shown = client.get(url).content.decode()
    assert shown.index("Newest") < shown.index("Middle") < shown.index("Oldest")
    assert "Single offer" not in shown  # it is on the page of its MPN

    def remove(quote):
        page = reverse("quote_remove", args=[quote.pk])
        return client.post(page, {"reason": "Typo"})["Location"]

    assert remove(single) == reverse("mpn_detail", args=[items[0].pk])
    assert remove(offer(ada, parts[0], "1: 1")) == "/parts/1102-001/"
    assert remove(Quote.objects.get(supplier="Newest")) == url
    assert "Newest" not in client.get(url).content.decode().split("<h2>Price lists")[1]

    client.force_login(ben)
    hidden = client.get(url)
    assert hidden.status_code == 200 and "Price lists" not in hidden.content.decode()


def test_rates_page(client, ada, ben, bank):
    client.force_login(ada)
    url = reverse("rates")
    shown = client.get(url).content.decode()
    assert "1.1" in shown and "2026-12-21" in shown and "No rate" in shown
    bank.rows = None
    assert "cannot be reached" in client.post(url, follow=True).content.decode()
    ExchangeRate.objects.update(published_on=date(2026, 1, 1))
    assert "Not updated for over a week" in client.get(url).content.decode()
    client.force_login(ben)
    assert client.post(url).status_code == 403


def test_prices_are_hidden_without_the_privilege(client, ben, ada, items, board):
    quote = offer(ada, items[0], "1: 0.0777")
    client.force_login(ben)
    for page in (reverse("mpn_detail", args=[items[0].pk]), "/parts/1102-001/"):
        shown = client.get(page).content.decode()
        assert "0.0777" not in shown and "Offers" not in shown
    for name, pk in (("pcb_cost", board.pk), ("quote_detail", quote.pk)):
        assert client.get(reverse(name, args=[pk])).status_code == 403
