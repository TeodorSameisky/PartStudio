"""The rules for symbols. As in the files, y points up."""

import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property

from partstudio.domain.cad.kicad.geometry import Box, Point, Shape, shapes_of
from partstudio.domain.cad.kicad.klc.findings import (
    TINY,
    Finding,
    about,
    at,
    check_fonts,
    check_name,
    listed,
    mm,
    same,
)
from partstudio.domain.cad.kicad.sexpr import Node, fields_of, parse
from partstudio.domain.cad.kicad.symbols import Unit, pin_numbers, unit_letters, units_of

GRID = 2.54  # 100 mil
TEXT = 1.27
SMALLEST_TEXT = 0.508
OUTLINE = 0.254
LONGEST = 7.62

REFERENCES = set(
    "A AE BT C D DS F FB FD FL H J JP K L LS M MK P Q R RN RT RV SW SYM #SYM "
    "T TC TJ TP U Y Z".split()
)

_BAR = re.compile(r"~\{[^{}]*\}")
_GROUND = re.compile(r"[AD]?(GND|VSS)[AD]?", re.IGNORECASE)
_GROUNDS = re.compile(r"GND|VSS", re.IGNORECASE)  # also GND2 or VSSB
_SUPPLY = re.compile(r"[AD]?(VCC|VDD|VBAT)[AD]?|V\+", re.IGNORECASE)
_OPEN = re.compile(r"N\.?C\.?|DNC", re.IGNORECASE)
_LOW = re.compile(r"[/!].+|.+#")
_LOW_SHAPES = {"inverted", "inverted_clock", "input_low", "clock_low", "output_low"}

FROM_LEFT, FROM_BELOW, FROM_RIGHT, FROM_ABOVE = 0, 90, 180, 270


@dataclass(frozen=True)
class Pin:
    text: str  # its number as it is written, which can be `[1-3]`
    name: str
    kind: str  # the electrical type
    shape: str
    at: Point  # where a wire begins
    angle: int
    length: float
    hidden: bool
    unit: int  # 0: of all units
    text_sizes: tuple[float, ...]

    @property
    def numbers(self) -> list[str]:
        return pin_numbers(self.text)


@dataclass(frozen=True)
class Symbol:
    node: Node
    units: list[Unit]
    pins: list[Pin]

    @cached_property
    def unit_numbers(self) -> list[int]:
        return sorted({unit.number for unit in self.units if unit.number}) or [0]

    @cached_property
    def bodies(self) -> dict[int, Shape]:
        """Of every unit the largest area in the colour of the background."""
        found = {}
        for number in self.unit_numbers:
            areas = [
                shape
                for unit in self.units
                if unit.number in (0, number) and unit.style <= 1
                for shape in shapes_of(unit.node)
                if shape.fill == "background"
            ]
            if areas:
                found[number] = max(areas, key=_area)
        return found

    @cached_property
    def stacks(self) -> list[list[Pin]]:
        """Pins at the same place, as they were drawn before KiCad 10."""
        places: defaultdict[tuple[float, float, int], list[Pin]] = defaultdict(list)
        for pin in self.pins:
            places[round(pin.at[0], 3), round(pin.at[1], 3), pin.unit].append(pin)
        return [pins for pins in places.values() if len(pins) > 1]

    @property
    def is_simple(self) -> bool:
        """Drawn like a resistor or a transistor, and not as a box with pins around it."""
        return len(self.pins) <= 2 or (len(self.pins) <= 4 and not self.bodies)

    def box(self, unit: int) -> Box:
        """Around the body, or around the pins if there is none."""
        if unit in self.bodies:
            return Box.around(self.bodies[unit].points)
        return Box.around(pin.at for pin in self.pins if pin.unit in (0, unit))

    def is_inside(self, pin: Pin, reach: float = -TINY) -> bool:
        """Whether it ends in the body, so that a wire would have to cross it."""
        end = Box.around([pin.at])
        return any(
            end in Box.around(body.points, reach)
            for unit, body in self.bodies.items()
            if body.is_rectangle and pin.unit in (0, unit)
        )


def _area(shape: Shape) -> float:
    box = Box.around(shape.points)
    return box.width * box.height


def _read(text: str) -> Symbol:
    node = parse(text)
    units = units_of(node)
    pins = [
        _pin(item, unit.number)
        for unit in units
        if unit.style <= 1
        for item in unit.node.all("pin")
    ]
    return Symbol(node, units, pins)


def _pin(node: Node, unit: int) -> Pin:
    x, y, angle = (*node.numbers("at"), 0.0, 0.0, 0.0)[:3]
    kind, shape, *_ = (*node.values, "", "")
    texts = [item for item in node.all("name", "number") if item.values]
    return Pin(
        text=node.value("number"),
        name="" if node.value("name") == "~" else node.value("name"),
        kind=kind,
        shape=shape,
        at=(x, y),
        angle=round(angle) % 360,
        length=node.numbers("length", (GRID,))[0],
        hidden=node.says("hide"),
        unit=unit,
        text_sizes=tuple(_text_size(item) for item in texts if item.values[0] not in ("", "~")),
    )


def _text_size(node: Node) -> float:
    effects = node.get("effects")
    font = effects.get("font") if effects else None
    return font.numbers("size", (TEXT,))[0] if font else TEXT


def _numbers(pins: Iterable[Pin]) -> list[str]:
    return [number for pin in pins for number in pin.numbers]


def _called(pins: Iterable[Pin]) -> str:
    return listed(sorted({pin.name for pin in pins}))


# --- How it is drawn -------------------------------------------------------


def _is_centred(symbol: Symbol) -> Iterator[Finding]:
    units = symbol.unit_numbers
    boxes = {unit: box for unit in units if (box := symbol.box(unit))}
    # Half a step beside it can be necessary, because the pins have to stay on the grid.
    beside = [unit for unit in boxes if max(map(abs, boxes[unit].middle)) > GRID / 2 + TINY]
    if not beside:
        return
    where = f"at the origin, but {at(boxes[beside[0]].middle)}"
    if len(units) == 1:
        text = f"The middle of the symbol is not {where}."
    elif len(beside) == 1:
        text = f"The middle of unit {unit_letters(beside[0])} is not {where}."
    else:
        text = f"The middle of units {listed(map(unit_letters, beside))} is not at the origin."
    far = any(Box.around([(0, 0)]) not in boxes[unit] for unit in beside)
    yield Finding("S3.1", text, must=far)


def _text_sizes(symbol: Symbol) -> Iterator[Finding]:
    wrong = [
        name
        for name, field in fields_of(symbol.node).items()
        if not name.startswith("ki_") and not same(_text_size(field), TEXT)
    ]
    if wrong:
        yield Finding("S3.2", f"The text is not {mm(TEXT)} high: {listed(wrong)}.", must=False)
    shown = [pin for pin in symbol.pins if pin.text_sizes and not pin.hidden]
    large = _numbers(pin for pin in shown if max(pin.text_sizes) > TEXT + TINY)
    small = _numbers(pin for pin in shown if min(pin.text_sizes) < SMALLEST_TEXT - TINY)
    for numbers, text in (
        (large, f"text that is larger than {mm(TEXT)}."),
        (small, f"text that is smaller than {mm(SMALLEST_TEXT)}."),
    ):
        yield from about("S3.2", "Pin", numbers, f"has {text}", f"have {text}", must=False)


def _outline(symbol: Symbol) -> Iterator[Finding]:
    if symbol.is_simple:
        return
    widths = {body.width for body in symbol.bodies.values() if body.has_line}
    if wrong := {width for width in widths if not same(width, OUTLINE)}:
        is_now = f"{mm(*wrong)} wide" if min(wrong) else "as wide as the schematic says"
        yield Finding("S3.3", f"The outline of the body is {is_now} instead of {mm(OUTLINE)}.")
    boxes = [unit for unit in symbol.units if unit.style <= 1 and unit.node.get("rectangle")]
    if boxes and not symbol.bodies:
        text = "The body is not filled with the colour of the background."
        yield Finding("S3.3", text, must=False)


def _pins_outside(symbol: Symbol) -> Iterator[Finding]:
    inside = _numbers(pin for pin in symbol.pins if not pin.hidden and symbol.is_inside(pin))
    yield from about("S3.5", "Pin", inside, "ends inside the body.", "end inside the body.")


def _name_offset(symbol: Symbol) -> Iterator[Finding]:
    names = symbol.node.get("pin_names")
    if not names or names.says("hide"):
        return
    offset = names.numbers("offset", (SMALLEST_TEXT,))[0]
    if offset > TEXT + TINY:
        text = f"The names of the pins are {mm(offset)} away from them. Allowed are {mm(TEXT)}."
        yield Finding("S3.6", text)
    elif TINY < offset < SMALLEST_TEXT - TINY:
        text = f"The names of the pins are only {mm(offset)} away from them."
        yield Finding("S3.6", f"{text} {mm(SMALLEST_TEXT)} are better.", must=False)


def _supply_unit(symbol: Symbol) -> Iterator[Finding]:
    if len(symbol.unit_numbers) > 1:
        numbers = _numbers(pin for pin in symbol.pins if not pin.unit and pin.kind == "power_in")
        text = "drawn in every unit. A unit only for the supply is better."
        yield from about("S3.8", "Pin", numbers, f"is {text}", f"are {text}", must=False)


def _one_style(symbol: Symbol) -> Iterator[Finding]:
    if any(unit.style > 1 for unit in symbol.units):
        yield Finding("S3.9", "There is a second way to draw it (De Morgan).", must=False)


# --- Pins ------------------------------------------------------------------


def _grid(symbol: Symbol) -> Iterator[Finding]:
    def is_on(pin: Pin) -> bool:
        grid = GRID / 2 if symbol.is_simple or pin.kind == "no_connect" else GRID
        return all(abs(math.remainder(value, grid)) < TINY for value in pin.at)

    numbers = _numbers(pin for pin in symbol.pins if not is_on(pin))
    text = f"not on the grid of {mm(GRID / 2 if symbol.is_simple else GRID)}."
    yield from about("S4.1", "Pin", numbers, f"is {text}", f"are {text}")


def _lengths(symbol: Symbol) -> Iterator[Finding]:
    pins = [pin for pin in symbol.pins if not pin.hidden and pin.length > TINY]
    long = _numbers(pin for pin in pins if pin.length > LONGEST + TINY)
    text = f"longer than {mm(LONGEST)}."
    yield from about("S4.1", "Pin", long, f"is {text}", f"are {text}")
    lengths = {round(pin.length, 3) for pin in pins}
    if len(lengths) > 1:
        yield Finding("S4.1", f"The pins have different lengths: {mm(*lengths)}.")
    if symbol.is_simple:
        return
    short = _numbers(pin for pin in pins if pin.length < GRID - TINY)
    text = f"shorter than {mm(GRID)}."
    yield from about("S4.1", "Pin", short, f"is {text}", f"are {text}", must=False)
    # 50 mil for every character, so that the number does not touch the body.
    most = max((len(pin.text) for pin in pins if len(pin.numbers) == 1), default=0)
    room = min(most * GRID / 2, LONGEST)
    if len(lengths) == 1 and most > 2 and room - TINY > max(lengths):
        text = f"Numbers with {most} characters need pins that are {mm(room)} long."
        yield Finding("S4.1", text, must=False)


def _numbers_once(symbol: Symbol) -> Iterator[Finding]:
    if symbol.node.says("duplicate_pin_numbers_are_jumpers"):
        return  # drawn that way on purpose
    seen, twice = set(), []
    for pin in symbol.pins:
        for number in pin.numbers:
            # The same pin can be drawn in several units, for example the supply.
            if number and (number, pin.unit) in seen:
                twice.append(number)
            seen.add((number, pin.unit))
    yield from about("S4.1", "Pin", twice, "is there more than once.", "are there more than once.")


def _names(symbol: Symbol) -> Iterator[Finding]:
    named = [pin for pin in symbol.pins if pin.name]
    if named and not symbol.is_simple:  # the pins of a connector or a switch need no names
        numbers = _numbers(pin for pin in symbol.pins if not pin.name and not pin.hidden)
        yield from about("S4.1", "Pin", numbers, "has no name.", "have no name.", must=False)
    many = _numbers(pin for pin in named if pin.name.count("/") > 1)
    text = "more than two functions in the name. KiCad has alternate functions for that."
    yield from about("S4.1", "Pin", many, f"has {text}", f"have {text}", must=False)


def _supply_places(symbol: Symbol) -> Iterator[Finding]:
    if symbol.is_simple or any(pin.kind == "power_out" for pin in symbol.pins):
        return  # a converter has its input on the left
    supply = [pin for pin in symbol.pins if pin.kind == "power_in" and not pin.hidden]
    if {pin.angle for pin in supply if _GROUNDS.search(pin.name)} >= {FROM_LEFT, FROM_RIGHT}:
        return  # an isolator has a supply on each side
    for names, side, where in (
        (_SUPPLY, FROM_ABOVE, "at the top"),
        (_GROUND, FROM_BELOW, "at the bottom"),
    ):
        wrong = [pin for pin in supply if names.fullmatch(pin.name) and pin.angle != side]
        text = f"({_called(wrong)}) should be {where}."
        yield from about("S4.2", "Pin", _numbers(wrong), text, text, must=False)


def _stacks(symbol: Symbol) -> Iterator[Finding]:
    numbers = _numbers(pin for pins in symbol.stacks for pin in pins)
    text = "on top of each other. “Convert Stacked Pins” in KiCad makes one pin of them."
    yield from about("S4.3", "Pin", numbers, f"are {text}", f"are {text}")
    groups = [*symbol.stacks, *([pin] for pin in symbol.pins if len(pin.numbers) > 1)]
    wrong = _numbers(pin for pins in groups for pin in pins if pin.kind == "no_connect")
    text = "drawn as one pin, although they are not connected (Unconnected)."
    yield from about("S4.3", "Pin", wrong, f"is {text}", f"are {text}")


def _types(symbol: Symbol) -> Iterator[Finding]:
    pins = [pin for pin in symbol.pins if not pin.hidden]
    unknown = _numbers(pin for pin in pins if pin.kind in ("unspecified", ""))
    text = "no electrical type."
    yield from about("S4.4", "Pin", unknown, f"has {text}", f"have {text}", must=False)
    if any(pin.kind != "passive" for pin in pins):  # otherwise it is a connector
        wrong = [
            pin
            for pin in pins
            if pin.kind not in ("power_in", "power_out", "unspecified")
            and (_GROUND.fullmatch(pin.name) or _SUPPLY.fullmatch(pin.name))
        ]
        text = f"({_called(wrong)}) should be of the type “Power input” or “Power output”."
        yield from about("S4.4", "Pin", _numbers(wrong), text, text)
    twice = _numbers(pin for pin in pins if pin.shape in _LOW_SHAPES and _BAR.search(pin.name))
    text = "inverted twice: by the shape and by the line above the name."
    yield from about("S4.4", "Pin", twice, f"is {text}", f"are {text}")


def _hidden(symbol: Symbol) -> Iterator[Finding]:
    hidden = [pin for pin in symbol.pins if pin.hidden]
    supply = _numbers(pin for pin in hidden if pin.kind == "power_in")
    text = "hidden. KiCad connects a hidden power input by its name, without a wire."
    yield from about("S4.6", "Pin", supply, f"is {text}", f"are {text}")
    stacked = {id(pin) for pins in symbol.stacks for pin in pins}  # S4.3 is about these
    others = _numbers(
        pin
        for pin in hidden
        if pin.kind not in ("power_in", "no_connect") and id(pin) not in stacked
    )
    text = "hidden, but not of the type “Unconnected”."
    yield from about("S4.6", "Pin", others, f"is {text}", f"are {text}")
    unused = [pin for pin in hidden if pin.kind == "no_connect" and symbol.bodies]
    loose = _numbers(pin for pin in unused if not symbol.is_inside(pin, TINY))
    text = "hidden outside of the body, where a wire can touch"
    yield from about(
        "S4.6", "Pin", loose, f"is {text} it unseen.", f"are {text} them unseen.", must=False
    )
    shown = [pin for pin in symbol.pins if not pin.hidden]
    wrong = [pin for pin in shown if _OPEN.fullmatch(pin.name) and pin.kind != "no_connect"]
    text = f"({_called(wrong)}) should be of the type “Unconnected”."
    yield from about("S4.6", "Pin", _numbers(wrong), text, text, must=False)
    open_pins = _numbers(pin for pin in shown if pin.kind == "no_connect")
    text = "of the type “Unconnected”, so"
    yield from about(
        "S4.6",
        "Pin",
        open_pins,
        f"is {text} it should be hidden.",
        f"are {text} they should be hidden.",
        must=False,
    )


def _active_low(symbol: Symbol) -> Iterator[Finding]:
    numbers = _numbers(
        pin
        for pin in symbol.pins
        if (pin.name and pin.shape in _LOW_SHAPES and not _BAR.search(pin.name))
        or _LOW.fullmatch(pin.name)
    )
    text = "active low. Show that by a line above the name: ~{RESET}."
    yield from about("S4.7", "Pin", numbers, f"is {text}", f"are {text}", must=False)


# --- Fields ----------------------------------------------------------------


def _reference(symbol: Symbol) -> Iterator[Finding]:
    field = fields_of(symbol.node).get("Reference")
    letters = field.values[-1] if field else ""
    if not letters:
        yield Finding("S6.1", "The reference is empty.")
    elif letters not in REFERENCES:
        text = "is not one of those in the convention, such as R, C, D, Q or U."
        yield Finding("S6.1", f"The reference “{letters}” {text}")


def _fields(symbol: Symbol) -> Iterator[Finding]:
    fields = fields_of(symbol.node)
    for names, hidden, should in (
        (("Reference", "Value"), True, "visible"),
        (("Footprint", "Datasheet", "Description"), False, "hidden"),
    ):
        wrong = [name for name in names if name in fields and fields[name].says("hide") == hidden]
        if wrong:
            yield Finding("S6.2", f"{listed(wrong)} should be {should}.")


_RULES: tuple[Callable[[Symbol], Iterator[Finding]], ...] = (
    *(_is_centred, _text_sizes, _outline, _pins_outside, _name_offset, _supply_unit, _one_style),
    *(_grid, _lengths, _numbers_once, _names, _supply_places, _stacks, _types, _hidden),
    *(_active_low, _reference, _fields),
)


def check_symbol(name: str, text: str) -> list[Finding]:
    symbol = _read(text)
    found = [*check_name(name), *check_fonts(symbol.node)]
    if symbol.node.get("power") is None:  # a supply symbol is no part, and has rules of its own
        found += [finding for rule in _RULES for finding in rule(symbol)]
    return found
