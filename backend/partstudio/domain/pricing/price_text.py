"""Read prices that people typed or that stand in a price list. Nothing is guessed."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from partstudio.core.money import SMALLEST_PRICE

SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}


class NotAPrice(ValueError):
    """The text cannot be read. The message says why."""


@dataclass(frozen=True)
class PriceFormat:
    """What the numbers of an offer mean."""

    currency: str
    decimal_comma: bool = False
    per: int = 1  # the prices are for this many pieces


def currency_of(text: str) -> str:
    """The code for a symbol such as €."""
    return SYMBOLS.get(text.strip().upper(), text.strip().upper())


def read_price(text: str, style: PriceFormat) -> Decimal:
    """A price above zero."""
    found = re.fullmatch(r"([€$£]|[A-Z]{3})?\s*([0-9.,]+)\s*([€$£]|[A-Z]{3})?", text.strip())
    if not found:
        raise NotAPrice(f"“{text}” is not a price.")
    for sign in (found[1], found[3]):
        if sign and currency_of(sign) != style.currency:
            raise NotAPrice(f"“{text}” is not in {style.currency}.")
    decimal, thousands = (",", ".") if style.decimal_comma else (".", ",")
    number = found[2]
    group, point = re.escape(thousands), re.escape(decimal)
    # 1,234 alone could be one or a thousand, so thousands need decimals behind them.
    plain, grouped = rf"[0-9]+({point}[0-9]{{1,8}})?", rf"[1-9][0-9]{{0,2}}({group}[0-9]{{3}})+"
    if re.fullmatch(grouped, number):
        raise NotAPrice(f"“{text}” is unclear. Check the decimal separator.")
    if not re.fullmatch(rf"{plain}|{grouped}{point}[0-9]{{1,8}}", number):
        raise NotAPrice(f"“{text}” is not a price.")
    value = Decimal(number.replace(thousands, "").replace(decimal, "."))
    if not 0 < value < 10**9:
        raise NotAPrice(f"“{text}” is not a price.")
    return value


def read_quantity(text: str) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,8}", text.strip()):
        raise NotAPrice(f"“{text}” is not a whole quantity.")
    return int(text)


def for_one(price: Decimal, per: int) -> Decimal:
    value = (price / per).quantize(SMALLEST_PRICE)
    if not value:
        raise NotAPrice("The price for one piece is too small.")
    return value


def read_breaks(typed: Iterable[tuple[int, str]], style: PriceFormat) -> dict[int, Decimal]:
    """Typed prices: the smallest quantity and the price for each."""
    breaks: dict[int, Decimal] = {}
    for quantity, text in typed:
        # Typed prices have no thousands separators, so both separators are clear.
        comma = "," in text and "." not in text
        value = read_price(text, PriceFormat(style.currency, comma))
        if not 1 <= quantity < 10**9:
            raise NotAPrice(f"“{quantity}” is not a whole quantity.")
        if quantity in breaks:
            raise NotAPrice(f"The quantity {quantity} is there twice.")
        breaks[quantity] = for_one(value, style.per)
    if not breaks:
        raise NotAPrice("Enter at least one price.")
    return breaks
