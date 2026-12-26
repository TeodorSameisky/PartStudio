"""Symbols, footprints and 3D models of the example, all drawn by the code below.

They follow the KiCad Library Convention, so that a reader sees how such files should look.
"""

import math
from collections.abc import Iterable, Sequence
from functools import cache
from itertools import pairwise
from typing import NamedTuple

from geometer.micro_step import (
    StepBody,
    StepDisk,
    StepExtrusionProfile,
    StepRing,
    build_micro_step,
)

from partstudio.domain.cad.uploads import File

type Files = tuple[File, ...]
type Point = tuple[float, float]
type Pin = tuple[str, str, str]  # number, name and electrical type
type Pins = Sequence[Pin | None]  # nothing where a place stays empty
type Rect = tuple[float, float, float, float]  # left, top, right, bottom
type Colour = tuple[float, float, float]

BLACK, GREY = (0.09, 0.09, 0.1), (0.45, 0.45, 0.47)
METAL, CERAMIC, GREEN = (0.78, 0.78, 0.76), (0.66, 0.54, 0.38), (0.13, 0.45, 0.2)
FONT = "(effects (font (size 1.27 1.27)){more})"
GRID = 2.54


# --- Symbols ---------------------------------------------------------------

WITHOUT = "(pin_numbers (hide yes)) (pin_names (offset 0) (hide yes))"
ONLY_NUMBERS = "(pin_names (offset 0.508) (hide yes))"
WITH_NAMES = "(pin_names (offset 0.508))"


class Sides(NamedTuple):
    """The pins of a box."""

    left: Pins = ()
    right: Pins = ()
    top: Pins = ()
    bottom: Pins = ()


def _symbol(name: str, pins: str, fields: Iterable[str], drawn: str, connected: str) -> File:
    """`pins` says which of their texts can be seen, and `connected` are the pins themselves."""
    return File(
        f"{name}.kicad_sym",
        '(kicad_symbol_lib (version 20261130) (generator "partstudio") (generator_version "11.0")'
        f' (symbol "{name}" {pins} (exclude_from_sim no) (in_bom yes) (on_board yes)'
        f' {" ".join(fields)} (symbol "{name}_0_1" {drawn}) (symbol "{name}_1_1" {connected})'
        " (embedded_fonts no)))".encode(),
    )


def _fields(name: str, reference: str, text: str, at: Point, below: Point) -> list[str]:
    """`at` and `below` are where the reference and the name begin."""
    return [
        _field("Reference", reference, *at, " (justify left)"),
        _field("Value", name, *below, " (justify left)"),
        *(_field(key, "", 0, 0, hidden=True) for key in ("Footprint", "Datasheet")),
        _field("Description", text, 0, 0, hidden=True),
    ]


def _field(
    name: str, text: str, x: float, y: float, more: str = "", *, hidden: bool = False
) -> str:
    hide = " (hide yes)" if hidden else ""
    return f'(property "{name}" "{text}" (at {x} {y} 0){hide} {FONT.format(more=more)})'


def _pin(pin: Pin, x: float, y: float, turned: int, long: float = GRID) -> str:
    """A pin that must stay open is hidden, and it ends at the outline of the symbol."""
    number, name, kind = pin
    font, hide = FONT.format(more=""), ""
    if kind == "no_connect":
        hide = " (hide yes)"
        x += round(math.cos(math.radians(turned))) * long
        y += round(math.sin(math.radians(turned))) * long
    return (
        f"(pin {kind} line (at {round(x, 3)} {round(y, 3)} {turned}) (length {long}){hide}"
        f' (name "{name}" {font}) (number "{number}" {font}))'
    )


def _stroke(points: Iterable[Point], width: float = 0.254) -> str:
    corners = " ".join(f"(xy {x} {y})" for x, y in points)
    return f"(polyline (pts {corners}) (stroke (width {width}) (type default)) (fill (type none)))"


def _box(left: float, top: float, right: float, bottom: float, fill: str) -> str:
    return (
        f"(rectangle (start {left} {round(top, 3)}) (end {right} {round(bottom, 3)})"
        f" (stroke (width 0.254) (type default)) (fill (type {fill})))"
    )


def _two_sided(name: str, text: str, body: str, reach: float) -> File:
    """`reach` is where the pins touch the body."""
    long = round(3.81 - reach, 3)
    pins = [
        _pin(("1", "", "passive"), 0, 3.81, 270, long),
        _pin(("2", "", "passive"), 0, -3.81, 90, long),
    ]
    fields = _fields(name, name, text, (GRID, 1.27), (GRID, -1.27))
    return _symbol(name, WITHOUT, fields, body, " ".join(pins))


def _box_with_pins(name: str, reference: str, text: str, sides: Sides) -> File:
    """All pins lie on the grid, and the middle is as close to the origin as that allows."""
    connector = reference == "J"
    half = 2.54 if connector else 10.16 if sides.top else 7.62
    rows, room = max(len(sides.left), len(sides.right)), 1.27 if connector else GRID
    first = GRID * ((rows - 1) // 2)
    top, bottom = first + room, first - GRID * (rows - 1) - room
    pins = [
        _pin(pin, x, first - GRID * row, turned)
        for side, x, turned in ((sides.left, -half - GRID, 0), (sides.right, half + GRID, 180))
        for row, pin in enumerate(side)
        if pin
    ]
    pins += [
        _pin(pin, GRID * (2 * column + 1 - len(side)), y, turned)
        for side, y, turned in ((sides.top, top + GRID, 270), (sides.bottom, bottom - GRID, 90))
        for column, pin in enumerate(side)
        if pin
    ]
    at, below = round(top + 1.27, 3), round(bottom - 1.27, 3)
    beside = GRID / 2 if sides.bottom else -half  # the pin in the middle
    return _symbol(
        name,
        ONLY_NUMBERS if connector else WITH_NAMES,
        _fields(name, reference, text, (-half, at), (beside, below)),
        _box(-half, top, half, bottom, "background"),
        " ".join(pins),
    )


# --- Footprints ------------------------------------------------------------

FROM_BODY, FROM_PAD = 0.11, 0.26  # how far the lines on the silkscreen stay away
SPACE, SPACE_OF_CONNECTOR = 0.25, 0.5  # around the pads and the body


class Drawn(NamedTuple):
    pads: list[str]
    lines: list[str]


def _footprint(name: str, text: str, tags: str, body: Rect, yard: Rect, drawn: Drawn) -> File:
    """`body` is the outline of the part and `yard` what has to stay free around it."""
    (left, top, right, bottom), through = body, "thru_hole" in drawn.pads[0]
    wide, high = right - left, bottom - top
    middle = (left + right) / 2, (top + bottom) / 2, 90 if high > wide else 0
    fitting = min(1.0, max(0.5, round(max(wide, high) / 4, 2)))
    texts = [
        f'(property "Reference" "REF**" {_written((0, yard[1] - 0.9, 0), "F.SilkS")})',
        f'(property "Value" "{name}" {_written((0, yard[3] + 0.9, 0), "F.Fab")})',
        f'(fp_text user "${{REFERENCE}}" {_written(middle, "F.Fab", fitting)})',
    ]
    return File(
        f"{name}.kicad_mod",
        '(kicad_footprint_lib (version 20261217) (generator "partstudio")'
        f' (generator_version "11.0") (footprint "{name}" (layer "F.Cu") (descr "{text}")'
        f' (tags "{tags}") (attr {"through_hole" if through else "smd"}) {" ".join(texts)}'
        f" {' '.join(drawn.lines)} {_frame(yard, 'F.CrtYd', 0.05)} {' '.join(drawn.pads)}"
        " (embedded_fonts no)))".encode(),
    )


def _written(at: tuple[float, float, int], layer: str, size: float = 1.0) -> str:
    x, y, angle = at
    return (
        f'(at {round(x, 3)} {round(y, 3)} {angle}) (layer "{layer}")'
        f" (effects (font (size {size} {size}) (thickness {round(size * 0.15, 3)})))"
    )


def _frame(rect: Rect, layer: str, width: float) -> str:
    left, top, right, bottom = rect
    return (
        f"(fp_rect (start {left} {top}) (end {right} {bottom})"
        f' (stroke (width {width}) (type solid)) (fill no) (layer "{layer}"))'
    )


def _path(points: Iterable[Point], layer: str, width: float, *, area: bool = False) -> str:
    """Lines from point to point, or the area between them."""
    corners = [(round(x, 3), round(y, 3)) for x, y in points]
    style = f'(stroke (width {width}) (type solid)) (layer "{layer}")'
    if area:
        written = " ".join(f"(xy {x} {y})" for x, y in corners)
        return f"(fp_poly (pts {written}) (fill yes) {style})"
    return " ".join(
        f"(fp_line (start {a} {b}) (end {c} {d}) {style})" for (a, b), (c, d) in pairwise(corners)
    )


def _outline(body: Rect) -> str:
    """The body, with a corner cut off beside the first pin."""
    left, top, right, bottom = body
    cut = min(1.0, (right - left) / 4, (bottom - top) / 4)
    corners = [(left + cut, top), (right, top), (right, bottom), (left, bottom), (left, top + cut)]
    return _path([*corners, corners[0]], "F.Fab", 0.1)


def _above_and_below(half: float, y: float) -> list[str]:
    """Lines on the silkscreen beside the body, where no pads are."""
    return [_path([(-half, side), (half, side)], "F.SilkS", 0.12) for side in (-y, y)]


def _arrow(x: float, top: float) -> str:
    """A small arrow to the first pad."""
    tip = top - FROM_PAD
    corners = [(x, tip), (x - 0.24, tip - 0.33), (x + 0.24, tip - 0.33)]
    return _path([*corners, corners[0]], "F.SilkS", 0.12, area=True)


def _pad(number: str, x: float, y: float, width: float, height: float) -> str:
    return (
        f'(pad "{number}" smd roundrect (at {round(x, 3)} {round(y, 3)}) (size {width} {height})'
        ' (layers "F.Cu" "F.Mask" "F.Paste") (roundrect_rratio 0.25))'
    )


def _hole(number: str, y: float, size: float, drill: float) -> str:
    """The first pad has corners, as on every board."""
    shape = "rect" if number == "1" else "circle"
    return (
        f'(pad "{number}" thru_hole {shape} (at 0 {round(y, 3)}) (size {size} {size})'
        f' (drill {drill}) (layers "*.Cu" "*.Mask"))'
    )


def _around(width: float, height: float) -> Rect:
    x, y = round(width / 2, 3), round(height / 2, 3)
    return -x, -y, x, y


def _yard(*rects: Rect, space: float = SPACE) -> Rect:
    """Around all of them, on a grid of 0.01 mm."""
    left, top, right, bottom = zip(*rects, strict=True)
    return (
        math.floor(round((min(left) - space) * 100, 3)) / 100,
        math.floor(round((min(top) - space) * 100, 3)) / 100,
        math.ceil(round((max(right) + space) * 100, 3)) / 100,
        math.ceil(round((max(bottom) + space) * 100, 3)) / 100,
    )


# --- 3D models -------------------------------------------------------------


def _model(name: str, *bodies: StepBody) -> File:
    return File(f"{name}.step", build_micro_step(model_name=name, bodies=bodies)[0].encode())


def _block(
    name: str, colour: Colour, low: float, high: float, *places: tuple[float, float, float, float]
) -> StepBody:
    """Blocks of the same height. Each is given by its centre, its width and its depth."""
    shapes = []
    for x, y, width, depth in places:
        a, b = width / 2, depth / 2
        corners = [(x - a, y - b), (x + a, y - b), (x + a, y + b), (x - a, y + b)]
        shapes.append(StepExtrusionProfile(StepRing.from_points(corners)))
    return StepBody(name, colour, low, high, tuple(shapes))


def _dot(colour: Colour, low: float, high: float, *places: tuple[float, float, float]) -> StepBody:
    disks = tuple(StepDisk(x, y, radius) for x, y, radius in places)
    return StepBody("mark", colour, low, high, disks)


def _legs(places: Iterable[tuple[float, float]], width: float, reach: float, bend: float) -> tuple:
    """Bent legs from the board up into the body, on the left and on the right."""
    steps = [
        ("foot", 0.0, 0.15, reach - bend, (reach + bend) / 2),
        ("leg", 0.0, 0.9, 0.18, bend),
        ("shoulder", 0.75, 0.9, 0.5, bend - 0.25),
    ]
    places = tuple(places)
    return tuple(
        _block(name, METAL, low, high, *((side * at, y, long, width) for side, y in places))
        for name, low, high, long, at in steps
    )


# --- What the parts of the example use -------------------------------------

CHIPS = {  # length, width and height of the part, then the pad and the distance of the pads
    "0402": (1.0, 0.5, 0.35, 0.54, 0.64, 0.98),
    "0603": (1.6, 0.8, 0.45, 0.8, 0.95, 1.65),
    "0805": (2.0, 1.25, 0.6, 1.0, 1.45, 1.9),
    "2512": (6.3, 3.2, 0.6, 1.25, 3.35, 5.85),
}


def _chip(letter: str, size: str, colour: Colour, text: str) -> Files:
    length, width, height, *pad, pitch = CHIPS[size]
    name, body = f"{letter}_{size}", _around(length, width)
    between = pitch / 2 - pad[0] / 2 - FROM_PAD
    drawn = Drawn(
        [_pad("1", -pitch / 2, 0, *pad), _pad("2", pitch / 2, 0, *pad)],
        [_frame(body, "F.Fab", 0.1)],
    )
    if between > 0:
        drawn.lines.extend(_above_and_below(between, width / 2 + FROM_BODY))
    yard = _yard(body, _around(pitch + pad[0], pad[1]))
    end = length * 0.18
    return (
        _footprint(name, f"{text} {size}", text.split()[1], body, yard, drawn),
        _model(
            name,
            _block("body", colour, 0.02, height - 0.02, (0, 0, length - 2 * end, width)),
            _block(
                *("ends", METAL, 0, height),
                *((side * (length - end) / 2, 0, end, width) for side in (-1, 1)),
            ),
        ),
    )


@cache  # a 3D model has the time in it, so the same one has to be used again
def resistor(size: str) -> Files:
    symbol = _two_sided("R", "Resistor", _box(-1.016, 2.54, 1.016, -2.54, "none"), 2.54)
    return symbol, *_chip("R", size, BLACK, "Chip resistor")


@cache
def capacitor(size: str) -> Files:
    plates = " ".join(_stroke([(-2.032, y), (2.032, y)], 0.508) for y in (0.762, -0.762))
    symbol = _two_sided("C", "Capacitor", plates, 0.762)
    return symbol, *_chip("C", size, CERAMIC, "Ceramic capacitor")


@cache
def small_outline(name: str, pins: int, size: Point, reach: float, longer: float) -> Files:
    """Legs on both sides that end at `reach`, with pads that are perhaps longer than usual."""
    (width, length), pitch = size, 1.27
    rows = pins // 2
    first, toe = pitch * (rows - 1) / 2, 0.35 + longer
    heel = width / 2 + 0.15
    long, at = round(reach + toe - heel, 3), (reach + toe + heel) / 2
    pads = [_pad(str(row + 1), -at, row * pitch - first, long, 0.6) for row in range(rows)]
    pads += [_pad(str(rows + row + 1), at, first - row * pitch, long, 0.6) for row in range(rows)]
    body = _around(width, length)
    lines = [
        _outline(body),
        *_above_and_below(width / 2, length / 2 + FROM_BODY),
        _arrow(-at, -first - 0.3),
    ]
    yard = _yard(body, _around(2 * (reach + 0.35), 0))
    text = f"{pins} pins, {pitch} mm pitch"
    places = [(side, row * pitch - first) for side in (-1, 1) for row in range(rows)]
    return (
        _footprint(name, text, "small outline", body, yard, Drawn(pads, lines)),
        _model(
            name,
            *_legs(places, 0.42, reach, width / 2 + 0.35),
            _block("body", BLACK, 0.12, 1.75, (0, 0, width, length)),
            _dot(GREY, 1.75, 1.76, (0.7 - width / 2, length / 2 - 0.7, 0.3)),
        ),
    )


@cache
def with_tab() -> Files:
    """SOT-223: three legs, and a wide one on the other side that is also pin 2."""
    pads = [_pad(str(row + 1), -3.15, (row - 1) * 2.3, 2.0, 1.5) for row in range(3)]
    pads.append(_pad("2", 3.15, 0, 2.0, 3.8))
    body = _around(3.5, 6.5)
    lines = [_outline(body), *_above_and_below(1.75, 3.25 + FROM_BODY), _arrow(-3.15, -3.05)]
    text = "3 pins and a tab for the heat"
    yard = _yard(body, _around(8.3, 0))
    return (
        _footprint("SOT-223", text, "regulator tab", body, yard, Drawn(pads, lines)),
        _model(
            "SOT-223",
            *_legs([(-1, y) for y in (-2.3, 0, 2.3)], 0.7, 3.5, 2.1),
            *_legs([(1, 0)], 3.0, 3.5, 2.1),
            _block("body", BLACK, 0.05, 1.65, (0, 0, 3.5, 6.5)),
        ),
    )


@cache
def in_a_row(name: str, poles: int, pitch: float, colour: Colour, size: Point) -> Files:
    """A connector with pins through the board. `size` is its width and its height."""
    width, height = size
    places = [index * pitch for index in range(poles)]
    body = (-width / 2, -pitch / 2, width / 2, round(places[-1] + pitch / 2, 3))
    pad, drill = (1.7, 1.0) if pitch < 3 else (2.6, 1.3)
    left, top, right, bottom = (
        body[0] - FROM_BODY,
        body[1] - FROM_BODY,
        body[2] + FROM_BODY,
        body[3] + FROM_BODY,
    )
    around = [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]
    corner = [(left - 0.24, top + 1), (left - 0.24, top - 0.24), (left + 1, top - 0.24)]
    drawn = Drawn(
        [_hole(str(index + 1), y, pad, drill) for index, y in enumerate(places)],
        [_outline(body), _path(around, "F.SilkS", 0.12), _path(corner, "F.SilkS", 0.12)],
    )
    symbol, _, _ = name.rpartition("_")
    numbered = [(str(index + 1), f"Pin_{index + 1}", "passive") for index in range(poles)]
    pins = 11.5 if colour == BLACK else height
    parts = [
        _block("pins", METAL, -3.0, pins, *((0, -y, 0.64, 0.64) for y in places)),
        _block("body", colour, 0, height, *((0, -y, width, pitch) for y in places)),
    ]
    if colour != BLACK:
        parts.append(_dot(METAL, height, height + 0.05, *((0, -y, 1.6) for y in places)))
    text, yard = f"{poles} poles, {pitch} mm pitch", _yard(body, space=SPACE_OF_CONNECTOR)
    return (
        _box_with_pins(symbol, "J", f"Connector with {poles} poles", Sides(numbered)),
        _footprint(name, text, "connector", body, yard, drawn),
        _model(name, *parts),
    )


def header() -> Files:
    return in_a_row("Header_1x06_2.54mm", 6, 2.54, BLACK, (2.54, 2.5))


def terminal() -> Files:
    return in_a_row("Terminal_1x03_5.08mm", 3, 5.08, GREEN, (8.2, 10.0))


# Name, what it is, and the pins on the left, on the right, at the top and at the bottom
CIRCUITS = {
    "driver": (
        *("Gate_driver_2ch", "Isolated gate driver, 2 channels"),
        "3 VCCI, 8 VCCI, 7 NC, 1 INA, 2 INB, 5 DISABLE, 6 DT, -, 4 GND",
        "16 VDDA, 15 OUTA, 14 VSSA, 13 NC, -, 12 NC, 11 VDDB, 10 OUTB, 9 VSSB",
    ),
    "can": (
        *("CAN_transceiver", "CAN FD transceiver"),
        *("1 TXD, 4 RXD, 8 STB", "7 CANH, -, 6 CANL", "3 VCC, 5 VIO", "2 GND"),
    ),
    "ldo": ("LDO_3V3", "Voltage regulator, 3.3 V", "3 VI", "2 VO", "", "1 GND"),
    "amplifier": (
        *("Isolated_amplifier", "Isolated amplifier"),
        *("1 VDD1, 2 VIN, -, 3 SHDN, 4 GND1", "8 VDD2, 7 VOUT+, -, 6 VOUT-, 5 GND2"),
    ),
}
# Name, number of pins, width and length of the body, and where the legs end
CASES = {
    "driver": ("SOIC-16W", 16, (7.5, 10.3), 5.15),
    "can": ("SOIC-8", 8, (3.9, 4.9), 3.0),
    "amplifier": ("SSO-8", 8, (6.8, 5.85), 5.75),
}
KINDS = {  # by how the name of a pin begins
    "NC": "no_connect",
    "CAN": "bidirectional",
    "OUT": "output",
    "VOUT": "output",
    "VO": "power_out",
    "RXD": "output",
    "VIN": "input",
    "V": "power_in",
    "GND": "power_in",
}


def _pins(text: str) -> Pins:
    """`-` stands for a place without a pin."""
    return [None if one == "-" else _named(*one.split()) for one in text.split(", ") if one]


def _named(number: str, name: str) -> Pin:
    kind = next((KINDS[start] for start in KINDS if name.startswith(start)), "input")
    return number, name, kind


def circuit(key: str, longer: float = 0) -> Files:
    """An integrated circuit, by its name in this example. The pads can be made longer."""
    name, text, *sides = CIRCUITS[key]
    symbol = _box_with_pins(name, "U", text, Sides(*map(_pins, sides)))
    return symbol, *(small_outline(*CASES[key], longer) if key in CASES else with_tab())
