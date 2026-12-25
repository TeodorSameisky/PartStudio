"""Read and show values such as 4k7, 100n or 0.1W."""

import re
from decimal import Decimal

from partstudio.core.text import plain

PREFIXES: dict[str, int] = {
    "p": -12, "n": -9, "u": -6, "µ": -6, "μ": -6, "m": -3, "k": 3, "K": 3, "M": 6, "G": 9, "T": 12,
}  # fmt: skip
SHOWN = {-12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}
# Only these units take a prefix. Elsewhere "m" would be ambiguous, as in mm.
SCALED = ("Ω", "F", "H", "V", "A", "W", "Hz", "s", "J")
COMMON = (*SCALED, "%", "°C", "ppm/K", "mm")
LARGEST = Decimal(10) ** 15
# The longer signs come first, because “<=” also starts with “<”.
LOOKUPS = {
    "<=": "lte", ">=": "gte", "≤": "lte", "≥": "gte", "<": "lt", ">": "gt", "=": "exact",
}  # fmt: skip


class NotAValue(ValueError):
    """The text cannot be read. The message says how to write it."""


def clean_unit(unit: str) -> str:
    unit = unit.strip().replace("\u2126", "Ω")
    return "Ω" if unit.casefold() in ("ohm", "ohms") else unit


def _number(text: str) -> Decimal:
    if re.fullmatch(r"[+-]?[1-9][0-9]*,[0-9]{3}", text):
        raise NotAValue(f"“{text}” can mean two things. Use a point for decimals.")
    if not re.fullmatch(r"[+-]?[0-9]+([.,][0-9]+)?", text):
        raise NotAValue("Enter a number")
    return Decimal(text.replace(",", "."))


def parse(text: str, unit: str) -> Decimal:
    """The value in the base unit, as a Decimal."""
    rest = re.sub(r"\s", "", text.replace("\u2126", "Ω").replace("\u2212", "-")).lstrip("±")
    if unit == "Ω":
        rest = re.sub(r"(ohms?|R)$", "Ω", rest, flags=re.ASCII | re.IGNORECASE)
    if unit and rest.endswith(unit):
        rest = rest[: -len(unit)]
    power = 0
    if unit in SCALED:
        points = "".join(PREFIXES) + (unit if len(unit) == 1 else "") + ("R" if unit == "Ω" else "")
        inside = re.fullmatch(rf"([+-]?[0-9]+)([{points}])([0-9]+)", rest)
        if inside:  # 4k7, 4R7, 3V3
            rest = f"{inside[1]}.{inside[3]}"
            power = PREFIXES.get(inside[2], 0)
        elif rest and rest[-1] in PREFIXES:
            power = PREFIXES[rest[-1]]
            rest = rest[:-1]
    try:
        value = _number(rest).scaleb(power)
    except NotAValue as error:
        if str(error) != "Enter a number":
            raise
        example = f"4.7 or 4k7 ({unit})" if unit in SCALED else f"4.7 {unit}".strip()
        raise NotAValue(f"“{text.strip()}” is not a value. Write it like {example}.") from error
    if (
        abs(value) >= LARGEST
        or len(value.as_tuple().digits) > 25
        or int(value.normalize().as_tuple().exponent) < -18
    ):
        raise NotAValue("This value is too large or too precise.")
    return value


def show(value: Decimal, unit: str) -> str:
    """4700 with Ω becomes 4.7 kΩ."""
    if unit not in SCALED:
        return plain(value) + ("%" if unit == "%" else f" {unit}" if unit else "")
    power = 0
    if value:
        power = max(-12, min(12, value.adjusted() // 3 * 3))
    return f"{plain(value.scaleb(-power))} {SHOWN[power]}{unit}"


def parse_filter(text: str, unit: str) -> dict[str, Decimal]:
    """Conditions on a number: 10k, 1k..10k, <=1 or >50."""
    text = text.strip()
    if ".." in text:
        low, high = text.split("..", 1)
        found = {}
        if low.strip():
            found["gte"] = parse(low, unit)
        if high.strip():
            found["lte"] = parse(high, unit)
        if not found:
            raise NotAValue("Write a range like 1k..10k.")
        return found
    for sign, lookup in LOOKUPS.items():
        if text.startswith(sign):
            return {lookup: parse(text.removeprefix(sign), unit)}
    return {"exact": parse(text, unit)}
