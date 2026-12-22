"""Connections to distributors.

A connection is a function that takes a Wanted and returns a list of offers:

    {"sku": str, "url": str, "stock": int or None, "currency": "EUR",
     "breaks": [[quantity, "unit price"], ...],
     "packaging": str, "maker": str, "seller": str}

The last three may be missing. `maker` is only there when the provider uses another name for
the manufacturer, `seller` only when it is not the provider itself.

It raises PriceError with a readable message when the provider cannot answer.
The manufacturer part number is the only thing that is sent.
"""

import re
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

from sources.models import match_key
from sources.names import maker_key

TIMEOUT = 10


class PriceError(Exception):
    pass


@dataclass(frozen=True)
class Wanted:
    """The MPN to ask for. Holds no database object, so providers can be asked in parallel."""

    mpn: str
    manufacturer: str
    names: tuple  # every known spelling of the manufacturer


@dataclass(frozen=True)
class Info:
    """What an administrator needs to know before using a provider."""

    keys: tuple  # settings that hold its access keys
    portal: str
    terms: str
    rule: str
    longest: int | None = None  # hours the terms allow, None if they name no time


INFO = {
    "digikey": Info(
        ("DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET"),
        "https://developer.digikey.com/",
        "https://developer.digikey.com/api-user-agreement",
        "DigiKey does not allow building a database from its data and names no time.",
    ),
    "mouser": Info(
        ("MOUSER_API_KEY",),
        "https://www.mouser.com/api-hub/",
        "https://www.mouser.com/apiterms/",
        "Mouser's terms appear to forbid keeping its data. Ask Mouser before you choose more "
        "than 0 hours.",
        0,
    ),
    "farnell": Info(
        ("FARNELL_API_KEY",),
        "https://partner.element14.com/",
        "https://partner.element14.com/terms",
        "Farnell's terms forbid keeping its data. Ask Farnell before you choose more than 0 hours.",
        0,
    ),
    "nexar": Info(
        ("NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"),
        "https://portal.nexar.com/",
        "https://nexar.com/api/legal",
        "Octopart's terms allow at most 24 hours. Every search uses up part of your plan.",
        24,
    ),
}


# --- Talking to a provider ------------------------------------------------


def _ask(method, url, **options):
    """The answer's status, JSON and text. Errors never show the address: it can hold a key."""
    try:
        answer = requests.request(method, url, timeout=TIMEOUT, allow_redirects=False, **options)
    except requests.RequestException:
        raise PriceError("The provider cannot be reached.") from None
    try:
        data = answer.json(parse_float=Decimal)
    except ValueError:
        data = None
    if answer.status_code == 429:
        raise PriceError("The provider's request limit is reached. Try again later.")
    return answer.status_code, data, answer.text


def _check(status, data):
    if status in (401, 403):
        raise PriceError("The provider refused the access key.")
    if status != 200 or not isinstance(data, dict):
        raise PriceError("The provider did not give a usable answer.")


_tokens = {}  # only in memory: address -> (token, time it ends)


def _token(url, name, scope=None):
    token, ends = _tokens.get(url, ("", 0))
    if time.monotonic() < ends:
        return token
    form = {
        "grant_type": "client_credentials",
        "client_id": getattr(settings, f"{name}_CLIENT_ID"),
        "client_secret": getattr(settings, f"{name}_CLIENT_SECRET"),
    }
    if scope:
        form["scope"] = scope
    status, data, _ = _ask("POST", url, data=form)
    if status in (400, 401, 403):
        raise PriceError("The provider refused the access key.")
    _check(status, data)
    token = data["access_token"]
    _tokens[url] = (token, time.monotonic() + int(data["expires_in"]) - 60)
    return token


def _with_token(url, name, scope, ask):
    """Ask with a token. A token that ended early is replaced once."""
    for last in (False, True):
        status, data, _ = ask(_token(url, name, scope))
        if status != 401 or last:
            return status, data
        _tokens.pop(url, None)


# --- Reading an answer ----------------------------------------------------


def _offer(*, sku, url, stock, currency, breaks, minimum=1, **more):
    """An offer in the form above, or None if it has no usable price."""
    minimum = max(int(minimum or 1), 1)
    prices = {}
    for quantity, price in sorted(breaks):
        if price > 0:
            # Below the minimum quantity nothing can be bought.
            prices[max(int(quantity), minimum)] = format(price.normalize(), "f")
    if not prices:
        return None
    url = url or ""
    return {
        "sku": str(sku),
        "url": url if url.startswith("https://") else "",
        "stock": None if stock is None or stock < 0 else int(stock),
        "currency": currency,
        "breaks": [list(pair) for pair in prices.items()],
        **{name: value for name, value in more.items() if value},
    }


def _number(value):
    try:
        found = Decimal(str(value))
    except InvalidOperation:
        raise PriceError("The provider did not give a usable answer.") from None
    if not found.is_finite():
        raise PriceError("The provider did not give a usable answer.")
    return found


def _local_number(text, currency):
    """Read a price such as $1,234.50 or 0,012 €."""
    digits = re.sub(r"[^0-9.,]", "", text or "").strip(".,")
    marks = [c for c in digits if c in ".,"]
    if not marks:
        return _number(digits or 0)
    decimal = marks[-1]
    if marks.count(decimal) > 1 or (currency == "JPY" and re.search(r"[.,]\d{3}$", digits)):
        return _number(re.sub(r"[.,]", "", digits))
    whole, _, rest = digits.rpartition(decimal)
    return _number(re.sub(r"[.,]", "", whole) + "." + rest)


def _same_part(item, products, mpn, maker):
    """The products that are this MPN, each with the provider's name for the manufacturer.

    Different manufacturers can use one number, so their names decide. Providers spell them
    differently: a single manufacturer with another name is accepted and its name is shown.
    """
    found = [(product, maker(product) or "") for product in products if mpn(product)]
    found = [pair for pair in found if match_key(mpn(pair[0])) == match_key(item.mpn)]
    names = {maker_key(name) for name in item.names}
    ours = [
        (product, "")
        for product, name in found
        if any(_same_maker(maker_key(name), known) for known in names)
    ]
    if ours:
        return ours
    others = {maker_key(name): name for _, name in found}
    if len(others) > 1:
        raise PriceError(
            f"Several manufacturers use this number: {', '.join(sorted(others.values()))}. "
            f"None of them is called {item.manufacturer}."
        )
    return found


def _same_maker(name, known):
    """Vishay is the same as Vishay Dale, and Würth Elektronik as Würth Elektronik eiSos."""
    short, long = sorted((name, known), key=len)
    return name == known or (len(short) >= 4 and long.startswith(short))


# --- The providers --------------------------------------------------------


def digikey(item):
    address = "https://api.digikey.com"
    country = "UK" if settings.PRICE_COUNTRY == "GB" else settings.PRICE_COUNTRY
    status, data = _with_token(
        f"{address}/v1/oauth2/token",
        "DIGIKEY",
        None,
        lambda token: _ask(
            "POST",
            f"{address}/products/v4/search/keyword",
            headers={
                "Authorization": f"Bearer {token}",
                "X-DIGIKEY-Client-Id": settings.DIGIKEY_CLIENT_ID,
                "X-DIGIKEY-Locale-Site": country,
                "X-DIGIKEY-Locale-Language": "en",
                "X-DIGIKEY-Locale-Currency": settings.COST_CURRENCY,
            },
            json={"Keywords": item.mpn, "Limit": 20},
        ),
    )
    _check(status, data)
    # DigiKey answers in another currency if the country's site does not offer this one.
    currency = (data.get("SearchLocaleUsed") or {}).get("Currency") or settings.COST_CURRENCY
    products = {
        product.get("ProductUrl"): product
        for name in ("ExactMatches", "Products")
        for product in data.get(name) or []
    }
    same = _same_part(
        item,
        products.values(),
        lambda product: product.get("ManufacturerProductNumber"),
        lambda product: (product.get("Manufacturer") or {}).get("Name"),
    )
    return [
        offer
        for product, maker in same
        for kind in product.get("ProductVariations") or []
        # Marketplace articles come from other sellers, with their own shipping costs.
        if not kind.get("MarketPlace")
        and (
            offer := _offer(
                sku=kind["DigiKeyProductNumber"],
                url=product.get("ProductUrl"),
                stock=kind.get("QuantityAvailableforPackageType"),
                currency=currency,
                minimum=kind.get("MinimumOrderQuantity"),
                breaks=[
                    (step["BreakQuantity"], _number(step["UnitPrice"]))
                    for step in kind.get("StandardPricing") or []
                ],
                packaging=(kind.get("PackageType") or {}).get("Name"),
                maker=maker,
            )
        )
    ]


def mouser(item):
    status, data, _ = _ask(
        "POST",
        "https://api.mouser.com/api/v1/search/partnumber",
        params={"apiKey": settings.MOUSER_API_KEY},
        json={"SearchByPartRequest": {"mouserPartNumber": item.mpn, "partSearchOptions": "Exact"}},
    )
    errors = data.get("Errors") if isinstance(data, dict) else None
    if errors:  # it says so with status 200
        about = " ".join(
            f"{error.get('Code')} {error.get('PropertyName')} {error.get('Message')}"
            for error in errors
        )
        if re.search(r"too ?many|limit|maximum calls", about, re.I):
            raise PriceError("The provider's request limit is reached. Try again later.")
        if re.search(r"api ?key|identifier", about, re.I):
            raise PriceError("The provider refused the access key.")
        raise PriceError("The provider did not give a usable answer.")
    _check(status, data)
    same = _same_part(
        item,
        (data.get("SearchResults") or {}).get("Parts") or [],
        lambda part: part.get("ManufacturerPartNumber"),
        lambda part: part.get("Manufacturer"),
    )
    offers = []
    for part, maker in same:
        steps = part.get("PriceBreaks") or []
        stock = re.sub(r"[^0-9]", "", str(part.get("AvailabilityInStock") or ""))
        offer = steps and _offer(
            sku=part["MouserPartNumber"],
            url=part.get("ProductDetailUrl"),
            stock=int(stock) if stock else None,
            currency=steps[0]["Currency"],  # set by the country of the Mouser account
            minimum=re.sub(r"[^0-9]", "", str(part.get("Min") or "")),
            breaks=[
                (step["Quantity"], _local_number(step["Price"], step["Currency"])) for step in steps
            ],
            maker=maker,
        )
        if offer:
            offers.append(offer)
    return offers


# Farnell does not say which currency a shop uses.
FARNELL_SHOPS = {
    **{
        code.upper(): (f"{code}.farnell.com", "EUR")
        for code in "at be de ee es fi fr ie it lt lv nl pt si sk".split()
    },
    "GB": ("uk.farnell.com", "GBP"),
    "CH": ("ch.farnell.com", "CHF"),
    "US": ("www.newark.com", "USD"),
    "CN": ("www.element14.cn", "CNY"),
}


def farnell(item):
    if settings.PRICE_COUNTRY not in FARNELL_SHOPS:
        raise PriceError(f"PartStudio knows no Farnell shop for {settings.PRICE_COUNTRY}.")
    shop, currency = FARNELL_SHOPS[settings.PRICE_COUNTRY]
    status, data, text = _ask(
        "GET",
        "https://api.element14.com/catalog/products",
        params={
            "versionNumber": "1.5",
            "term": f"manuPartNum:{item.mpn}",
            "storeInfo.id": shop,
            "resultsSettings.offset": 0,
            "resultsSettings.numberOfResults": 20,
            "resultsSettings.responseGroup": "medium",
            "callInfo.responseDataFormat": "JSON",
            "callInfo.apiKey": settings.FARNELL_API_KEY,
        },
    )
    if status == 403 and "over" in text.lower():
        raise PriceError("The provider's request limit is reached. Try again later.")
    _check(status, data)
    found = data.get("manufacturerPartNumberSearchReturn") or {}
    products = found.get("products") or []
    same = _same_part(
        item,
        products if isinstance(products, list) else [products],
        lambda product: product.get("translatedManufacturerPartNumber"),
        lambda product: product.get("brandName") or product.get("vendorName"),
    )
    offers = []
    for product, maker in same:
        steps = product.get("prices") or []
        pack = max(int(product.get("packSize") or 1), 1)
        stock = (product.get("stock") or {}).get("level", product.get("inv"))
        offer = _offer(
            sku=product["sku"],
            url=product.get("productURL"),
            stock=None if stock is None else int(stock) * pack,
            currency=currency,
            minimum=int(product.get("translatedMinimumOrderQuality") or 1) * pack,
            breaks=[  # quantities and prices are per pack
                (int(step["from"]) * pack, _number(step["cost"]) / pack)
                for step in (steps if isinstance(steps, list) else [steps])
            ],
            packaging=product.get("packageName") or product.get("unitOfMeasure"),
            maker=maker,
        )
        if offer:
            offers.append(offer)
    return offers


NEXAR_QUERY = """
query Prices($mpn: String!, $country: String!, $currency: String!) {
  supSearchMpn(q: $mpn, country: $country, currency: $currency, limit: 3) {
    results { part {
      mpn
      manufacturer { name }
      sellers(authorizedOnly: true) {
        company { name }
        offers {
          sku clickUrl inventoryLevel moq packaging
          prices { quantity price currency }
        }
      }
    } }
  }
}
"""


def nexar(item):
    """Octopart. Every part in the answer counts, so only a few are asked for."""
    status, data = _with_token(
        "https://identity.nexar.com/connect/token",
        "NEXAR",
        "supply.domain",
        lambda token: _ask(
            "POST",
            "https://api.nexar.com/graphql",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "query": NEXAR_QUERY,
                "variables": {
                    "mpn": item.mpn,
                    "country": settings.PRICE_COUNTRY,
                    "currency": settings.COST_CURRENCY,
                },
            },
        ),
    )
    errors = data.get("errors") if isinstance(data, dict) else None
    if errors and any("limit" in str(error.get("message")).lower() for error in errors):
        raise PriceError("The part limit of your Octopart plan is reached.")
    _check(status, data)
    if errors:
        raise PriceError("The provider did not give a usable answer.")
    results = ((data.get("data") or {}).get("supSearchMpn") or {}).get("results") or []
    same = _same_part(
        item,
        [result["part"] for result in results],
        lambda part: part["mpn"],
        lambda part: part["manufacturer"]["name"],
    )
    offers = []
    for part, maker in same:
        for seller in part["sellers"]:
            for entry in seller["offers"]:
                steps = entry["prices"]
                currencies = [step["currency"] for step in steps]
                if not steps:
                    continue
                wanted = settings.COST_CURRENCY
                currency = wanted if wanted in currencies else currencies[0]
                offer = _offer(
                    sku=entry["sku"],
                    url=entry["clickUrl"],
                    stock=entry["inventoryLevel"],
                    currency=currency,
                    minimum=entry.get("moq"),
                    breaks=[
                        (step["quantity"], _number(step["price"]))
                        for step in steps
                        if step["currency"] == currency
                    ],
                    packaging=entry.get("packaging"),
                    maker=maker,
                    seller=seller["company"]["name"],
                )
                if offer:
                    offers.append(offer)
    return offers


ALL = {"digikey": digikey, "mouser": mouser, "farnell": farnell, "nexar": nexar}


def has_keys(code):
    return code in INFO and all(getattr(settings, name) for name in INFO[code].keys)


# Provider code -> function, for the providers whose access keys are set.
CONNECTIONS = {code: connection for code, connection in ALL.items() if has_keys(code)}
