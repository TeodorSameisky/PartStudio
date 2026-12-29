"""What all connections share: asking over HTTP, tokens, and reading answers carefully."""

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import requests
from django.conf import settings
from django.db import models

from partstudio.core.errors import Unavailable
from partstudio.core.text import match_key, plain
from partstudio.domain.manufacturers.names import maker_key

TIMEOUT = 10  # seconds


@dataclass(frozen=True)
class Wanted:
    """The MPN to ask for. Holds no database record, so providers can be asked in parallel."""

    mpn: str
    manufacturer: str
    names: tuple[str, ...]  # every known spelling of the manufacturer
    currency: str  # the company's. A provider may answer in another one.


@dataclass(frozen=True)
class Found:
    """One article of a distributor. Prices are for one piece, as text without rounding."""

    sku: str
    url: str
    stock: int | None
    currency: str
    breaks: list[tuple[int, str]]  # smallest quantity and price
    packaging: str = ""
    maker: str = ""  # only if the provider uses another name for the manufacturer
    seller: str = ""  # only if it is not the provider itself


class Counted(models.TextChoices):
    """What a provider counts of all that it is asked."""

    REQUESTS = "requests"
    PARTS = "parts"  # in its answers


class Period(models.TextChoices):
    """How long it counts before it starts again."""

    DAY = "day"
    MONTH = "month"


@dataclass
class Meter:
    """How much one question used of what the provider counts."""

    used: int = 0


def unusable() -> Unavailable:
    return Unavailable("The provider did not give a usable answer.")


def limit_reached() -> Unavailable:
    return Unavailable("The provider's request limit is reached. Try again later.")


def refused() -> Unavailable:
    return Unavailable("The provider refused the access key.")


# --- Talking to a provider -------------------------------------------------


@dataclass(frozen=True)
class Answer:
    status: int
    data: Any  # the JSON, or None
    text: str

    def usable(self) -> dict[str, Any]:
        """The JSON object of a successful answer."""
        if self.status in (401, 403):
            raise refused()
        if self.status != 200 or not isinstance(self.data, dict):
            raise unusable()
        return self.data


def request(method: str, url: str, *, meter: Meter | None = None, **options: Any) -> Answer:
    """Ask a provider. Errors never show the address, because it can hold a key.

    With a meter, the provider counts this request. It may do so even if no answer arrives.
    """
    if meter is not None:
        meter.used += 1
    try:
        answer = requests.request(method, url, timeout=TIMEOUT, allow_redirects=False, **options)
    except requests.RequestException:
        raise Unavailable("The provider cannot be reached.") from None
    try:
        data = answer.json(parse_float=Decimal)
    except ValueError:
        data = None
    if answer.status_code == 429:
        raise limit_reached()
    return Answer(answer.status_code, data, answer.text)


_tokens: dict[str, tuple[str, float]] = {}  # only in memory: address -> (token, time it ends)


def _token(url: str, name: str, scope: str) -> str:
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
    answer = request("POST", url, data=form)
    if answer.status in (400, 401, 403):
        raise refused()
    data = answer.usable()
    token = data["access_token"]
    _tokens[url] = (token, time.monotonic() + int(data["expires_in"]) - 60)
    return token


def request_with_token(url: str, name: str, scope: str, send: Callable[[str], Answer]) -> Answer:
    """Send a request with a token. A token that ended early is replaced once."""
    answer = send(_token(url, name, scope))
    if answer.status == 401:
        _tokens.pop(url, None)
        answer = send(_token(url, name, scope))
    return answer


# --- Reading an answer -----------------------------------------------------


def article(
    *,
    sku: Any,
    url: str | None,
    stock: int | None,
    currency: str,
    breaks: Iterable[tuple[int, Decimal]],
    minimum: Any = 1,
    packaging: str | None = "",
    maker: str = "",
    seller: str = "",
) -> list[Found]:
    """One article, or nothing if it has no usable price."""
    minimum = max(int(minimum or 1), 1)
    prices = {}
    for quantity, price in sorted(breaks):
        if price > 0:
            # Below the minimum quantity nothing can be bought.
            prices[max(int(quantity), minimum)] = plain(price)
    if not prices:
        return []
    url = url or ""
    return [
        Found(
            sku=str(sku),
            url=url if url.startswith("https://") else "",
            stock=None if stock is None or stock < 0 else int(stock),
            currency=currency,
            breaks=list(prices.items()),
            packaging=packaging or "",
            maker=maker,
            seller=seller,
        )
    ]


def number(value: Any) -> Decimal:
    try:
        found = Decimal(str(value))
    except InvalidOperation:
        raise unusable() from None
    if not found.is_finite():
        raise unusable()
    return found


def local_number(text: str | None, currency: str) -> Decimal:
    """Read a price such as $1,234.50 or 0,012 €."""
    digits = re.sub(r"[^0-9.,]", "", text or "").strip(".,")
    marks = [c for c in digits if c in ".,"]
    if not marks:
        return number(digits or 0)
    decimal = marks[-1]
    if marks.count(decimal) > 1 or (currency == "JPY" and re.search(r"[.,]\d{3}$", digits)):
        return number(re.sub(r"[.,]", "", digits))
    whole, _, rest = digits.rpartition(decimal)
    return number(re.sub(r"[.,]", "", whole) + "." + rest)


def digits_of(text: Any) -> str:
    return re.sub(r"[^0-9]", "", str(text or ""))


def same_part(
    item: Wanted,
    products: Iterable[Any],
    mpn: Callable[[Any], str | None],
    maker: Callable[[Any], str | None],
) -> list[tuple[Any, str]]:
    """The products that are this MPN, each with the provider's name for the manufacturer.

    Different manufacturers can use one number, so their names decide. Providers spell them
    differently: a single manufacturer with another name is accepted and its name is shown.
    """
    key = match_key(item.mpn)
    found = [
        (product, maker(product) or "")
        for product in products
        if match_key(mpn(product) or "") == key
    ]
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
        raise Unavailable(
            f"Several manufacturers use this number: {', '.join(sorted(others.values()))}. "
            f"None of them is called {item.manufacturer}."
        )
    return found


def _same_maker(name: str, known: str) -> bool:
    """Vishay is the same as Vishay Dale, and Würth Elektronik as Würth Elektronik eiSos."""
    short, long = sorted((name, known), key=len)
    return name == known or (len(short) >= 4 and long.startswith(short))
