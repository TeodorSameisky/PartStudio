"""The answers below have the form that each provider documents. No test asks a real one."""

import json
import logging

import pytest
import requests
from django.urls import reverse

from prices import providers, services
from prices.models import Provider
from prices.providers import PriceError, Wanted
from sources.services import create_mpn

ITEM = Wanted("LM358DR", "Texas Instruments", ("Texas Instruments", "TI"))
TOKEN = {"access_token": "secret-token", "expires_in": 599}


@pytest.fixture(autouse=True)
def keys(settings):
    settings.COST_CURRENCY, settings.PRICE_COUNTRY = "EUR", "DE"
    for info in providers.INFO.values():
        for name in info.keys:
            setattr(settings, name, f"secret-{name}")
    providers._tokens.clear()


@pytest.fixture
def web(monkeypatch):
    """`web.answers` maps a part of the address to (status, content), or to an error."""

    class Web:
        answers, asked = {}, []

        def request(self, method, url, **options):
            self.asked.append((url, options))
            found = next(value for part, value in self.answers.items() if part in url)
            if isinstance(found, Exception):
                raise found
            answer = requests.Response()
            answer.status_code, content = found
            answer._content = (
                content if isinstance(content, str) else json.dumps(content)
            ).encode()
            return answer

    found = Web()
    found.answers, found.asked = {"token": (200, TOKEN)}, []
    monkeypatch.setattr(providers.requests, "request", found.request)
    return found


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
    reel, tape = providers.digikey(ITEM)
    assert reel["breaks"] == [[2500, "0.08123"]] and reel["packaging"] == "Tape & Reel (TR)"
    assert tape == {
        "sku": "296-1014-1-ND",
        "url": "https://www.digikey.de/LM358DR",
        "stock": 51000,
        "currency": "EUR",
        "breaks": [[1, "0.27"], [10, "0.182"]],
        "packaging": "Cut Tape (CT)",
    }
    providers.digikey(ITEM)
    assert [("token" in url) for url, _ in web.asked] == [True, False, False]  # token is reused
    sent = web.asked[1][1]
    assert sent["json"] == {"Keywords": "LM358DR", "Limit": 20}
    assert sent["headers"]["X-DIGIKEY-Locale-Site"] == "DE"


def test_a_refused_token_is_replaced_once(web):
    web.answers["keyword"] = (401, {"title": "Unauthorized"})
    with pytest.raises(PriceError, match="refused the access key"):
        providers.digikey(ITEM)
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
    [offer] = providers.mouser(ITEM)
    assert offer["breaks"] == [[1, "0.25"], [2500, "0.079"]]
    assert (offer["stock"], offer["currency"]) == (12345, "EUR")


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
    assert str(providers._local_number(text, currency)) == value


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
    web.answers["element14"] = (
        200,
        {"manufacturerPartNumberSearchReturn": {"numberOfResults": 2, "products": [FARNELL, pack]}},
    )
    single, ten = providers.farnell(ITEM)
    assert single["breaks"] == [[5, "0.3"], [100, "0.12"]]  # nothing below the minimum
    assert ten["breaks"] == [[10, "0.2"]] and ten["stock"] == 7000
    assert web.asked[0][1]["params"]["storeInfo.id"] == "de.farnell.com"
    settings.PRICE_COUNTRY = "CH"
    assert providers.farnell(ITEM)[0]["currency"] == "CHF"
    settings.PRICE_COUNTRY = "XX"
    with pytest.raises(PriceError, match="no Farnell shop"):
        providers.farnell(ITEM)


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
    arrow, tme = providers.nexar(ITEM)
    assert (arrow["seller"], arrow["stock"], arrow["currency"]) == ("Arrow", None, "USD")
    assert (tme["seller"], tme["stock"], tme["breaks"]) == ("TME", 9, [[1, "0.1"]])
    web.answers["graphql"] = (200, {"data": {"supSearchMpn": {"results": None}}})
    assert providers.nexar(ITEM) == []


def test_only_the_same_part_of_the_same_manufacturer(web):
    def ask(*products):
        web.answers["keyword"] = (200, {"Products": list(products)})
        return providers.digikey(ITEM)

    assert ask() == [] and ask(digikey_product("LM358DR2G")) == []
    assert ask(digikey_product("LM 358-DR"))  # spelling does not matter
    other = digikey_product(maker="onsemi", ProductUrl="https://x")
    assert all("maker" not in offer for offer in ask(digikey_product(), other))
    assert len(ask(digikey_product(), other)) == 2
    assert ask(other)[0]["maker"] == "onsemi"  # shown, because the name differs
    with pytest.raises(PriceError, match="Several manufacturers"):
        ask(other, digikey_product(maker="Diodes", ProductUrl="https://y"))


def test_unsafe_links_are_dropped(web):
    web.answers["keyword"] = (200, {"Products": [digikey_product(ProductUrl="javascript:x")]})
    assert providers.digikey(ITEM)[0]["url"] == ""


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
    with pytest.raises(PriceError, match=message):
        providers.ALL[code](ITEM)


@pytest.mark.django_db
@pytest.mark.parametrize("code", providers.ALL)
def test_keys_never_appear_in_messages_or_logs(web, code, caplog, monkeypatch):
    monkeypatch.setitem(services.CONNECTIONS, code, providers.ALL[code])
    provider = Provider.objects.get(code=code)
    caplog.set_level(logging.DEBUG)
    broken = {"Errors": [], "SearchResults": {"Parts": [{"ManufacturerPartNumber": 5}]}}
    for problem in (requests.ConnectionError("https://x/?apiKey=secret-KEY"), (200, broken)):
        web.answers[""] = problem
        answer = services._ask(provider, ITEM)
        assert "secret" not in answer.error + caplog.text


def test_keys_decide_what_is_connected(settings):
    assert providers.has_keys("digikey") and not providers.has_keys("unknown")
    settings.DIGIKEY_CLIENT_SECRET = ""
    assert not providers.has_keys("digikey")


def test_admin_pages(client, make_user, web, monkeypatch):
    client.force_login(make_user("admin", "part.view", "price.manage"))
    url = reverse("provider_edit", args=["mouser"])
    assert "MOUSER_API_KEY" in client.get(url).content.decode()
    monkeypatch.setitem(services.CONNECTIONS, "mouser", providers.mouser)
    web.answers["mouser"] = (200, {"Errors": [], "SearchResults": {"Parts": []}})
    shown = client.post(url, {"task": "check"}, follow=True).content.decode()
    assert "Mouser answers." in shown and "secret" not in shown
    web.answers["mouser"] = (403, {})
    assert "refused" in client.post(url, {"task": "check"}, follow=True).content.decode()
    Provider.objects.filter(code="mouser").update(cache_hours=24)
    assert "Check the terms" in client.get(reverse("provider_list")).content.decode()


def test_the_check_passes_when_others_make_the_part_too(make_user, web, monkeypatch):
    admin = make_user("admin", "price.manage")
    monkeypatch.setitem(services.CONNECTIONS, "digikey", providers.digikey)
    others = [digikey_product(maker=name, ProductUrl=f"https://{name}") for name in ("a", "b")]
    web.answers["keyword"] = (200, {"Products": [*others, digikey_product()]})
    assert services.check(admin, Provider.objects.get(code="digikey")) == ""


def test_all_providers_are_asked_for_an_mpn(client, make_user, web, monkeypatch):
    user = make_user("ada", "part.view", "source.draft")
    item = create_mpn(user, manufacturer="Texas Instruments", mpn="LM358DR", confirmed=True)
    monkeypatch.setitem(services.CONNECTIONS, "digikey", providers.digikey)
    monkeypatch.setitem(services.CONNECTIONS, "mouser", providers.mouser)
    Provider.objects.update(enabled=True)
    web.answers["keyword"] = (200, {"Products": [digikey_product(maker="Other name")]})
    web.answers["mouser"] = (200, {"Errors": [], "SearchResults": {"Parts": [mouser_part()]}})
    client.force_login(user)
    shown = client.post(reverse("mpn_detail", args=[item.pk]), {"task": "prices"}).content.decode()
    assert "0.182 EUR" in shown and "0.079 EUR" in shown
    assert "Cut Tape (CT)" in shown and "Made by Other name" in shown
