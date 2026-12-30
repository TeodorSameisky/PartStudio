"""Symbols: what KiCad shows in a schematic.

A file of KiCad (`.kicad_sym`) is a library with any number of symbols. PartStudio keeps every
symbol on its own, as a library of one, and joins them again for the package.
"""

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from django.conf import settings

from partstudio.core.text import natural_key
from partstudio.domain.cad.kicad.sexpr import (
    Edit,
    Node,
    Unreadable,
    apply,
    check_version,
    field_text,
    fields_of,
    filled,
    fingerprint,
    only_own_fields,
    parse,
    pieces,
    quote,
    read_text,
    unquote,
    without,
)

OLDEST, NEWEST = 20251024, 20261130  # the file formats of KiCad 10 and 11
MOST_PINS = 10_000

KEPT_FIELDS = {"Reference", "Value", "Footprint", "Datasheet", "Description"}
OF_THE_PART = {"Footprint", "Datasheet"}  # stay empty, because every part has its own

_NAME = re.compile(r'\(symbol\s+"([^"\\]*(?:\\.[^"\\]*)*)"')
_NUMBER = re.compile(r'\(number\s+"([^"\\]*(?:\\.[^"\\]*)*)"')
_UNIT = re.compile(r"_(\d+)_(\d+)$")
_STACKED = re.compile(r"((?:\\.|[^,\\])*)(?:,|$)")
_DASH = re.compile(r"((?:\\.|[^-\\])*)-(.*)", re.DOTALL)
_ESCAPED = re.compile(r"\\([\[\],\-\\])")


@dataclass(frozen=True)
class Library:
    """A file with symbols. Only their names are read until one of them is needed."""

    version: int
    texts: Mapping[str, str]  # by the name of the symbol


@dataclass(frozen=True)
class Symbol:
    """One symbol that needs no other one."""

    name: str
    version: int
    text: str
    left_out: tuple[str, ...] = ()  # the names of fields that belong to a part

    @property
    def content(self) -> bytes:
        return library_file(self.version, [self.text])

    @property
    def fingerprint(self) -> str:
        return fingerprint(parse(self.text))


def read_library(content: bytes) -> Library:
    text = read_text(content)
    if not text.startswith("(kicad_symbol_lib"):
        raise Unreadable("This is not a symbol library of KiCad.")
    texts, header = {}, []
    for piece in pieces(text):
        if found := _NAME.match(piece):
            texts[unquote(found[1])] = piece
        else:
            header.append(piece)
    version = check_version(parse(f"(library {' '.join(header)})"), OLDEST, NEWEST)
    return Library(version, texts)


def library_file(version: int, texts: Iterable[str]) -> bytes:
    """The symbols as a file of KiCad."""
    symbols = "".join(f"\n\t{text}" for text in texts)
    return (
        f"(kicad_symbol_lib\n\t(version {version})\n\t(generator {quote('partstudio')})"
        f"\n\t(generator_version {quote(f'{settings.KICAD_VERSION}.0')}){symbols}\n)\n"
    ).encode()


# --- One symbol of a library -----------------------------------------------


def take_symbol(library: Library, name: str) -> Symbol:
    """The symbol without what it takes from another one, and without the data of a part."""
    chain = [name]
    while parent := parse(library.texts[chain[-1]]).value("extends"):
        if parent not in library.texts:
            raise Unreadable(f"{name} is derived from {parent}, which is not in this file.")
        if parent in chain:
            raise Unreadable(f"{name} is derived from itself.")
        chain.append(parent)
    text = library.texts[chain.pop()]
    while chain:
        text = _derived(text, chain.pop(), library)
    node = parse(text)
    edits, left_out = only_own_fields(text, node, KEPT_FIELDS, OF_THE_PART)
    if files := node.get("embedded_files"):
        edits.append(without(text, files))
        left_out.append("embedded files")
    return Symbol(name, library.version, apply(text, edits), tuple(left_out))


def _derived(text: str, name: str, library: Library) -> str:
    """What KiCad makes of `(symbol "LM358" (extends "LM2904") …)`, with the text of LM2904."""
    own_text = library.texts[name]
    base, own = parse(text), parse(own_text)
    edits = _renamed(text, base, name)
    before, added = fields_of(base), []
    for title, field in fields_of(own).items():
        piece = own_text[field.start : field.end]
        if title not in before:
            added.append(f"\n\t\t{piece}")
        elif field.values[-1] or title not in KEPT_FIELDS:
            edits.append(Edit(before[title].start, before[title].end, piece))
    if added:
        end = max((field.end for field in before.values()), default=base.end - 1)
        edits.append(Edit(end, end, "".join(added)))
    return apply(text, edits)


def _renamed(text: str, node: Node, name: str) -> list[Edit]:
    """A new name for the symbol. Its units repeat it: LM358_1_1."""
    edits = []
    for item in (node, *node.all("symbol")):
        found = _NAME.match(text, item.start)
        if found is None:
            raise Unreadable("A symbol in this file has no name.")
        unit = _UNIT.search(found[1]) if item is not node else None
        new = quote(name + (unit[0] if unit else ""))[1:-1]
        edits.append(Edit(found.start(1), found.end(1), new))
    return edits


# --- What is in it ---------------------------------------------------------


@dataclass(frozen=True)
class Unit:
    """The drawings and pins of a unit. Number 0 belongs to all units, style 0 to all styles."""

    number: int
    style: int
    node: Node


def units_of(node: Node) -> list[Unit]:
    found = []
    for item in node.all("symbol"):
        if unit := _UNIT.search(item.values[0] if item.values else ""):
            found.append(Unit(int(unit[1]), int(unit[2]), item))
    return found


def unit_letters(unit: int) -> str:
    """As KiCad counts units: A to Z, then AA."""
    letters = ""
    while unit:
        unit, rest = divmod(unit - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def symbol_facts(text: str) -> dict[str, Any]:
    """What the pages, the checks and the interfaces to KiCad need to know."""
    node = parse(text)
    pins: list[dict[str, Any]] = [
        {
            "number": number,
            "name": pin.value("name"),
            "type": pin.values[0] if pin.values else "",
            "unit": unit.number,
        }
        for unit in units_of(node)
        if unit.style <= 1  # a second style draws the same pins in another way
        for pin in unit.node.all("pin")
        for number in pin_numbers(pin.value("number"))
    ]
    if len(pins) > MOST_PINS:
        raise Unreadable("This symbol has too many pins.")
    pins.sort(key=lambda pin: (natural_key(pin["number"]), pin["unit"]))
    return {
        "reference": field_text(node, "Reference"),
        "description": field_text(node, "Description"),
        "keywords": field_text(node, "ki_keywords"),
        "units": max((unit.number for unit in units_of(node)), default=1) or 1,
        "pins": pins,
        "pads": _pads_of_pins(node),
        "power": node.get("power") is not None,
        "exclude_from_sim": node.says("exclude_from_sim"),
    }


def _pads_of_pins(node: Node) -> dict[str, dict[str, list[str]]]:
    """For footprints whose pads have other numbers than the pins: the pads of every pin."""
    return {
        footprint: {
            number: [pad for pad in pin_numbers(pads) if pad]
            for pin, pads in known.items()
            for number in pin_numbers(pin)
        }
        for footprint, known in _pin_maps(node).items()
    }


def _pin_maps(node: Node) -> dict[str, dict[str, str]]:
    """The same as KiCad writes it, where one text can stand for several pins or pads."""
    known, associated = node.get("pin_maps"), node.get("associated_footprints")
    maps = {
        item.values[0]: dict(
            entry.values[:2] for entry in item.all("entry") if len(entry.values) > 1
        )
        for item in (known.all("pin_map") if known else ())
    }
    return {
        item.values[0].rpartition(":")[2]: maps[item.value("map")]
        for item in (associated.all("footprint") if associated else ())
        if item.value("map") in maps
    }


def pin_numbers(text: str) -> list[str]:
    """One pin can stand for several: `[1-3,7]` means 1, 2, 3 and 7."""
    if not (text.startswith("[") and text.endswith("]")):
        return [text]
    numbers: list[str] = []
    for item in _items(text[1:-1]):
        if not (found := _DASH.fullmatch(item)):
            numbers.append(_ESCAPED.sub(r"\1", item))
            continue
        first, last = (_ESCAPED.sub(r"\1", side).strip() for side in found.groups())
        name, start = _split_number(first)
        if (name, start) == (first, "") or _split_number(last)[0] != name:
            return [text]
        end = _split_number(last)[1]
        if not end or not int(start) <= int(end) < int(start) + MOST_PINS:
            return [text]
        numbers += [f"{name}{value}" for value in range(int(start), int(end) + 1)]
    return numbers or [text]


def _items(text: str) -> Iterator[str]:
    for found in _STACKED.finditer(text):
        if item := found[1].strip():
            yield item


def _split_number(text: str) -> tuple[str, str]:
    """A12 is made of A and 12."""
    digits = text[len(text.rstrip("0123456789")) :][-9:]
    return text[: len(text) - len(digits)], digits


# --- For the package -------------------------------------------------------


def with_footprints_of(library: str, footprints: Iterable[str], text: str) -> str:
    """Let the symbol refer to footprints by the name of the library they are published in."""
    known, node = set(footprints), parse(text)
    associated, edits = node.get("associated_footprints"), []
    for item in associated.all("footprint") if associated else ():
        name = item.values[0].rpartition(":")[2]
        if name in known:
            piece = text[item.start : item.end]
            new = piece.replace(quote(item.values[0]), quote(f"{library}:{name}"), 1)
            edits.append(Edit(item.start, item.end, new))
    return apply(text, edits)


# --- For one part ----------------------------------------------------------


def of_part(
    symbol: Symbol,
    name: str,
    fields: Mapping[str, str],
    footprint: str,
    *,
    visible: Collection[str] = (),
) -> Symbol:
    """The symbol as one part has it: with all its fields, and for its footprint only.

    The schematic shows the reference and the value, and of the added fields those in `visible`.

    Every pin gets the number of its pad. A pin map would not work here: it is for a footprint in
    a certain library, and a tool that copies both into a project gives the library another name.
    """
    text = _in_one_style(symbol.text)
    node = parse(text)
    replaced = node.all("pin_maps", "associated_footprints", "in_bom", "on_board")
    edits = [*_renamed(text, node, name), *(without(text, item) for item in replaced)]
    pads = _pin_maps(node).get(footprint, {})
    for unit in units_of(node):
        for pin in unit.node.all("pin"):
            if pad := pads.get(pin.value("number")):
                edits.append(_renumbered(text, pin, pad))
    added = ["(in_bom yes)", f"(on_board {'yes' if footprint else 'no'})"]
    known = fields_of(node)
    for title, value in fields.items():
        if title in known:
            edits.append(filled(text, known[title], value))
        else:
            below = known.get("Value") if title in visible else None
            added.append(_new_field(title, value, below))
    first = min((item.start for item in known.values()), default=node.end - 1)
    edits.append(Edit(first, first, "".join(f"{piece}\n\t\t" for piece in added)))
    return Symbol(name, symbol.version, apply(text, edits))


def _in_one_style(text: str) -> str:
    """The first body style, as the one that stands for all.

    KiCad 11 places a part from its panel in style 0, which means every style at once. It would
    draw them on top of each other, and lose the wires at every pin that belongs to one of them.
    """
    node = parse(text)
    edits = [without(text, item) for item in node.all("body_styles")]
    for unit in units_of(node):
        if unit.style > 1:
            edits.append(without(text, unit.node))
        elif found := _NAME.match(text, unit.node.start):
            edits.append(Edit(found.end(1) - 1, found.end(1), "0"))
    return apply(text, edits)


def _renumbered(text: str, pin: Node, number: str) -> Edit:
    found = _NUMBER.match(text, item.start) if (item := pin.get("number")) else None
    if found is None:
        raise Unreadable("A pin in this file has no number.")
    return Edit(found.start(1), found.end(1), quote(number)[1:-1])


def _new_field(name: str, value: str, below: Node | None) -> str:
    """Hidden, or below another one until KiCad arranges the fields itself."""
    at, hide, aligned = "0 0", "yes", ""
    if below:
        x, y, *_ = below.numbers("at", (0, 0))
        at, hide = f"{x:g} {y - 2.54:g}", "no"
        if (effects := below.get("effects")) and (justify := effects.get("justify")):
            aligned = f" (justify {' '.join(justify.values)})"
    look = (
        f"(show_name no) (do_not_autoplace no) (hide {hide})"
        f" (effects (font (size 1.27 1.27)){aligned})"
    )
    return f"(property {quote(name)} {quote(value)} (at {at} 0) {look})"
