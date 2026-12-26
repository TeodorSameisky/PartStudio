"""What is checked before somebody approves a symbol or a footprint.

The pins of a symbol must be the pads of its footprint. And both should be drawn as the KiCad
Library Convention says.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.conf import settings

from partstudio.core.text import in_natural_order
from partstudio.domain.cad.contents import text_of
from partstudio.domain.cad.kicad.klc import Finding, check_footprint, check_symbol
from partstudio.domain.cad.models import ItemKind, ItemVersion

type Facts = Mapping[str, Any]  # what `symbol_facts` and `footprint_facts` found


def check_convention(version: ItemVersion) -> list[Finding]:
    return check_drawing(version.item.kind, version.item.name, text_of(version))


def check_drawing(kind: str, name: str, text: str) -> list[Finding]:
    """What the convention says about it, except for the rules that the company does not follow."""
    check = check_symbol if kind == ItemKind.SYMBOL else check_footprint
    return [one for one in check(name, text) if one.rule not in settings.KLC_EXCEPT]


# --- Do they fit? ----------------------------------------------------------


@dataclass(frozen=True)
class Findings:
    """Errors must be corrected, because KiCad could not make a board from this. Notes are to be
    read by whoever approves it."""

    errors: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def check_pair(symbol: Facts | None, footprint: Facts | None, footprint_name: str = "") -> Findings:
    """Without one of the two there is nothing to compare, but still something to say."""
    errors, notes = [], []
    if symbol:
        errors += _nameless(symbol)
        notes += _left_out(symbol, "a symbol")
    if footprint:
        notes += _left_out(footprint, "a footprint")
    if symbol and footprint and not symbol["power"]:
        wanted = _pads_of_pins(symbol, footprint_name)
        pads = set(footprint["pads"])
        without = {number for number, needed in wanted.items() if not needed or needed - pads}
        if without:
            errors.append(
                f"The footprint has no pad for {_named('pin', in_natural_order(without))}."
            )
        if left := in_natural_order(pads.difference(*wanted.values())):
            notes.append(f"The symbol has no pin for {_named('pad', left)}.")
    return Findings(tuple(errors), tuple(notes))


def _pads_of_pins(symbol: Facts, footprint: str) -> dict[str, set[str]]:
    """The pads that each pin needs. KiCad 11 can connect a pin with pads of another number."""
    others = symbol["pads"].get(footprint, {})
    numbers = {pin["number"] for pin in symbol["pins"]} - {""}
    return {number: set(others.get(number, [number])) for number in numbers}


def _nameless(symbol: Facts) -> list[str]:
    names = [pin["name"] or "a pin without a name" for pin in symbol["pins"] if not pin["number"]]
    return [f"The symbol has a pin without a number: {_some(names)}."] if names else []


def _left_out(item: Facts, what: str) -> list[str]:
    names = item.get("left_out")  # only known since the upload, not in the file itself
    return (
        [f"Not taken over, because many parts can share {what}: {_some(names)}."] if names else []
    )


def _named(word: str, numbers: list[str]) -> str:
    return f"{word} {numbers[0]}" if len(numbers) == 1 else f"the {word}s {_some(numbers)}"


def _some(texts: Iterable[str], most: int = 8) -> str:
    texts = list(texts)
    shown = ", ".join(texts[:most])
    return shown if len(texts) <= most else f"{shown} and {len(texts) - most} more"
