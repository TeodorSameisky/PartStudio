"""The answers below have the form that each provider documents. No test asks a real one."""

import json
import logging
from contextlib import suppress
from typing import Any

import pytest
import requests

from partstudio.core.errors import Unavailable
from partstudio.domain.pricing import distributors
from partstudio.domain.pricing.models import Provider, ProviderUsage
from partstudio.domain.pricing.providers import CONNECTIONS, base
from partstudio.domain.pricing.providers.base import Meter, Wanted, local_number
from tests import world

ITEM = Wanted("LM358DR", "Texas Instruments", ("Texas Instruments", "TI"), "EUR")
TOKEN = {"access_token": "secret-token", "expires_in": 599}


@pytest.fixture(autouse=True)
def keys(settings):
    settings.PRICE_COUNTRY = "DE"
    for connection in CONNECTIONS.values():
        for name in connection.keys:
            setattr(settings, name, f"secret-{name}")
    base._tokens.clear()


class Web:
    """`answers` maps a part of the address to (status, content), or to an error."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {"token": (200, TOKEN)}
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **options: Any) -> requests.Response:
        self.asked.append((url, options))
        found = next(value for part, value in self.answers.items() if part in url)
        if isinstance(found, Exception):
            raise found
        answer = requests.Response()
        answer.status_code, content = found
        answer._content = (content if isinstance(content, str) else json.dumps(content)).encode()
        return answer


@pytest.fixture
def web(monkeypatch):
    found = Web()
    monkeypatch.setattr(base.requests, "request", found.request)
    return found


def ask(code):
    return CONNECTIONS[code].ask(ITEM, Meter())


def used(code):
    """How much one question costs, whatever comes of it."""
    meter = Meter()
    with suppress(Unavailable):
        CONNECTIONS[code].ask(ITEM, meter)
    return meter.used


def digikey_product(mpn="LM358DR", maker="Texas Instruments", **more):
    return {
        "ManufacturerProductNumber": mpn,
        "Manufacturer": {"Id": 296, "Name": maker},
        "ProductUrl": f"https://www.digikey.de/{mpn}",
        "ProductVariations": [
            {
                "DigiKeyProductNumber": "296-1014-2-ND",
                "PackageType": {"Id": 1, "Name": "Tape & Reel (TR)"},
                "QuantityAvailableforPackageType": 50000,
                "MinimumOrderQuantity": 2500,
                "StandardPricing": [
                    {"BreakQuantity": 2500, "UnitPrice": 0.08123, "TotalPrice": 203.08}
                ],
            },
            {
                "DigiKeyProductNumber": "296-1014-1-ND",
                "PackageType": {"Id": 2, "Name": "Cut Tape (CT)"},
                "QuantityAvailableforPackageType": 51000,
                "MinimumOrderQuantity": 1,
                "StandardPricing": [
                    {"BreakQuantity": 1, "UnitPrice": 0.27},
                    {"BreakQuantity": 10, "UnitPrice": 0.182},
                ],
            },
            {
                "DigiKeyProductNumber": "other-seller",
                "MarketPlace": True,
                "StandardPricing": [{"BreakQuantity": 1, "UnitPrice": 0.01}],
            },
        ],
        **more,
    }


def test_digikey(web):
    product = digikey_product()
    web.answers["keyword"] = (
        200,
        {
            "ExactMatches": [product],
            "Products": [product, digikey_product("LM358DRG4")],
            "SearchLocaleUsed": {"Site": "DE", "Language": "en", "Currency": "EUR"},
        },
    )
    reel, tape = ask("digikey")
    assert reel.breaks == [(2500, "0.08123")] and reel.packaging == "Tape & Reel (TR)"
    assert (tape.sku, tape.url) == ("296-1014-1-ND", "https://www.digikey.de/LM358DR")
    assert (tape.stock, tape.currency, tape.packaging) == (51000, "EUR", "Cut Tape (CT)")
    assert tape.breaks == [(1, "0.27"), (10, "0.182")] and tape.maker == ""
    ask("digikey")
    assert [("token" in url) for url, _ in web.asked] == [True, False, False]  # token is reused
    sent = web.asked[1][1]
    assert sent["json"] == {"Keywords": "LM358DR", "Limit": 20}
    assert sent["headers"]["X-DIGIKEY-Locale-Site"] == "DE"
    assert sent["headers"]["X-DIGIKEY-Locale-Currency"] == "EUR"


def test_a_refused_token_is_replaced_once(web):
    web.answers["keyword"] = (401, {"title": "Unauthorized"})
    with pytest.raises(Unavailable, match="refused the access key"):
        ask("digikey")
    assert ["token" in url for url, _ in web.asked] == [True, False, True, False]


def mouser_part(**more):
    return {
        "ManufacturerPartNumber": "LM358DR",
        "Manufacturer": "Texas Instruments",
        "MouserPartNumber": "595-LM358DR",
        "ProductDetailUrl": "https://www.mouser.de/ProductDetail/595-LM358DR",
        "AvailabilityInStock": "12345",
        "Min": "1",
        "PriceBreaks": [
            {"Quantity": 1, "Price": "0,25 €", "Currency": "EUR"},
            {"Quantity": 2500, "Price": "0,079 €", "Currency": "EUR"},
        ],
        **more,
    }


def test_mouser(web):
    parts = [mouser_part(), mouser_part(MouserPartNumber="x", PriceBreaks=[])]
    web.answers["mouser"] = (200, {"Errors": [], "SearchResults": {"Parts": parts}})
    [offer] = ask("mouser")
    assert offer.breaks == [(1, "0.25"), (2500, "0.079")]
    assert (offer.stock, offer.currency) == (12345, "EUR")


@pytest.mark.parametrize(
    ("text", "currency", "value"),
    [
        ("$1,234.50", "USD", "1234.50"),
        ("1.234,50 €", "EUR", "1234.50"),
        ("0,012 €", "EUR", "0.012"),
        ("$0.10", "USD", "0.10"),
        ("¥1,234", "JPY", "1234"),
        ("¥12", "JPY", "12"),
        ("1 234 567,8 €", "EUR", "1234567.8"),
        ("", "EUR", "0"),
    ],
)
def test_local_numbers(text, currency, value):
    assert str(local_number(text, currency)) == value


FARNELL = {
    "sku": "3118474",
    "brandName": "TEXAS INSTRUMENTS",
    "translatedManufacturerPartNumber": "LM358DR",
    "translatedMinimumOrderQuality": 5,
    "productURL": "https://de.farnell.com/3118474",
    "packSize": 1,
    "packageName": "Each",
    "stock": {"level": 700},
    "prices": [{"from": 1, "to": 99, "cost": 0.3}, {"from": 100, "to": 999, "cost": 0.12}],
}


def test_farnell(web, settings):
    pack = {**FARNELL, "sku": "2", "packSize": 10, "translatedMinimumOrderQuality": 1}
    pack["prices"] = {"from": 1, "to": 999999999, "cost": 2}
    found = {"numberOfResults": 2, "products": [FARNELL, pack]}
    web.answers["element14"] = (200, {"manufacturerPartNumberSearchReturn": found})
    single, ten = ask("farnell")
    assert single.breaks == [(5, "0.3"), (100, "0.12")]  # nothing below the minimum
    assert ten.breaks == [(10, "0.2")] and ten.stock == 7000
    assert web.asked[0][1]["params"]["storeInfo.id"] == "de.farnell.com"
    settings.PRICE_COUNTRY = "CH"
    assert ask("farnell")[0].currency == "CHF"
    settings.PRICE_COUNTRY = "XX"
    with pytest.raises(Unavailable, match="no Farnell shop"):
        ask("farnell")


def test_octopart(web):
    def seller(name, stock, prices):
        offer = {"sku": "S1", "clickUrl": "https://octopart.com/c", "inventoryLevel": stock}
        return {"company": {"name": name}, "offers": [{**offer, "moq": None, "prices": prices}]}

    part = {
        "mpn": "LM358DR",
        "manufacturer": {"name": "Texas Instruments"},
        "sellers": [
            seller("Arrow", -1, [{"quantity": 1, "price": 0.2, "currency": "USD"}]),
            seller("TME", 9, [{"quantity": 1, "price": 0.1, "currency": "EUR"}]),
            seller("No price", 9, []),
        ],
    }
    web.answers["graphql"] = (200, {"data": {"supSearchMpn": {"results": [{"part": part}]}}})
    arrow, tme = ask("nexar")
    assert (arrow.seller, arrow.stock, arrow.currency) == ("Arrow", None, "USD")
    assert (tme.seller, tme.stock, tme.breaks) == ("TME", 9, [(1, "0.1")])
    web.answers["graphql"] = (200, {"data": {"supSearchMpn": {"results": None}}})
    assert ask("nexar") == []


def test_every_request_counts_but_not_the_sign_in(web):
    web.answers["keyword"] = (200, {"Products": []})
    web.answers[""] = (500, "<h1>Oops</h1>")
    assert [used(code) for code in ("digikey", "mouser", "farnell")] == [1, 1, 1]
    web.answers["keyword"] = (401, {})
    assert used("digikey") == 2  # it asks once more with a new token
    web.answers["token"] = (400, {})
    base._tokens.clear()
    assert used("digikey") == 0


def test_octopart_counts_parts_instead(web):
    other = {"part": {"mpn": "LM358", "manufacturer": {"name": "onsemi"}, "sellers": []}}
    for answer, parts in (
        ({"data": {"supSearchMpn": {"results": [other] * 3}}}, 3),  # also those of no use
        ({"data": {"supSearchMpn": {"results": [other]}}, "errors": [{"message": "Oops"}]}, 1),
        ({"data": {"supSearchMpn": {"results": None}}}, 0),
    ):
        web.answers["graphql"] = (200, answer)
        assert used("nexar") == parts


def test_only_the_same_part_of_the_same_manufacturer(web):
    def found(*products):
        web.answers["keyword"] = (200, {"Products": list(products)})
        return ask("digikey")

    assert found() == [] and found(digikey_product("LM358DR2G")) == []
    assert found(digikey_product("LM 358-DR"))  # spelling does not matter
    other = digikey_product(maker="onsemi", ProductUrl="https://x")
    assert [offer.maker for offer in found(digikey_product(), other)] == ["", ""]
    assert found(other)[0].maker == "onsemi"  # shown, because the name differs
    with pytest.raises(Unavailable, match="Several manufacturers"):
        found(other, digikey_product(maker="Diodes", ProductUrl="https://y"))


def test_unsafe_links_are_dropped(web):
    web.answers["keyword"] = (200, {"Products": [digikey_product(ProductUrl="javascript:x")]})
    assert ask("digikey")[0].url == ""


LIMIT, REFUSED, UNUSABLE = "limit.* is reached", "refused the access key", "usable answer"


@pytest.mark.parametrize(
    ("code", "status", "content", "message"),
    [
        ("digikey", 429, {}, LIMIT),
        ("digikey", 500, "<h1>Oops</h1>", UNUSABLE),
        ("mouser", 200, {"Errors": [{"Code": "Invalid", "PropertyName": "API Key"}]}, REFUSED),
        ("mouser", 200, {"Errors": [{"Code": "TooManyRequests"}]}, LIMIT),
        ("mouser", 200, {"Errors": [{"Code": "Other"}]}, UNUSABLE),
        ("farnell", 403, "<h1>Developer Inactive</h1>", REFUSED),
        ("farnell", 403, "<h1>Developer Over Rate</h1>", LIMIT),
        ("nexar", 401, {"errors": [{"message": "Token validation failed."}]}, REFUSED),
        ("nexar", 200, {"errors": [{"message": "You exceeded your part limit"}]}, LIMIT),
        ("nexar", 200, {"errors": [{"message": "Oops"}], "data": None}, UNUSABLE),
    ],
)
def test_problems_are_explained(web, code, status, content, message):
    web.answers[""] = (status, content)  # every address except the token
    with pytest.raises(Unavailable, match=message):
        ask(code)


@pytest.mark.django_db
@pytest.mark.parametrize("code", CONNECTIONS)
def test_keys_never_appear_in_messages_or_logs(web, code, caplog):
    provider = Provider.objects.get(code=code)
    caplog.set_level(logging.DEBUG)
    broken = {"Errors": [], "SearchResults": {"Parts": [{"ManufacturerPartNumber": 5}]}}
    for problem in (requests.ConnectionError("https://x/?apiKey=secret-KEY"), (200, broken)):
        web.answers[""] = problem
        (answer,) = distributors._ask([provider], ITEM)
        assert "secret" not in answer.error + caplog.text


def test_keys_decide_what_can_be_connected(settings):
    assert CONNECTIONS["digikey"].has_keys
    settings.DIGIKEY_CLIENT_SECRET = ""
    assert not CONNECTIONS["digikey"].has_keys


def test_the_check_passes_when_others_make_the_part_too(boss, web):
    others = [digikey_product(maker=name, ProductUrl=f"https://{name}") for name in ("a", "b")]
    web.answers["keyword"] = (200, {"Products": [*others, digikey_product()]})
    provider = Provider.objects.get(code="digikey")
    distributors.check(boss, provider)
    web.answers["keyword"] = (403, {})
    with pytest.raises(Unavailable, match="refused"):
        distributors.check(boss, provider)


def test_all_providers_are_asked_for_an_mpn(ada, web):
    item = world.new_mpn(ada, "LM358DR", "Texas Instruments")
    both = Provider.objects.filter(code__in=["digikey", "mouser"])
    both.update(enabled=True, cache_hours=24)
    web.answers["keyword"] = (200, {"Products": [digikey_product(maker="Other name")]})
    web.answers["mouser"] = (200, {"Errors": [], "SearchResults": {"Parts": [mouser_part()]}})
    digikey, mouser = distributors.get_prices(ada, item, ask="all")
    assert digikey.offers[1].breaks == [(1, "0.27"), (10, "0.182")]
    assert digikey.offers[1].maker == "Other name"
    assert mouser.offers[0].breaks[1] == (2500, "0.079")
    # What is kept is the same as what was asked for.
    assert distributors.get_prices(ada, item) == [digikey, mouser]
    counted = ProviderUsage.objects.values_list("provider", "used")
    assert dict(counted) == {"digikey": 1, "mouser": 1}
