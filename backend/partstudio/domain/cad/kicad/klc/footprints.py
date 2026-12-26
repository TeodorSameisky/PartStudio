"""The rules for footprints. As in the files, y points down."""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

from partstudio.domain.cad.kicad.footprints import footprint_in, models_of
from partstudio.domain.cad.kicad.geometry import Box, Point, Shape, shapes_of
from partstudio.domain.cad.kicad.klc.distance import is_near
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
from partstudio.domain.cad.kicad.pads import NOTHING, Pad, pads_of
from partstudio.domain.cad.kicad.sexpr import Node, fields_of, parse

THINNEST, THICKEST = 0.10, 0.15  # of lines on the silkscreen and the fabrication layer
TEXT, TEXT_LINE = 1.0, 0.15
SMALLEST_TEXT = 0.5
YARD_LINE, YARD_GRID = 0.05, 0.01
YARD_SPACE = 0.15  # is enough for the smallest parts, 0.25 mm is usual
CLOSED = 0.02  # KiCad overlooks smaller gaps
RING = 0.15
HOLE = 0.2
SILK_TO_PAD = 0.1  # between the edges
BESIDE = 0.05  # that far the middle of a part may be away from the origin

SILK, FAB, YARD = "F.SilkS", "F.Fab", "F.CrtYd"
NAMES = {SILK: "silkscreen", FAB: "fabrication layer", YARD: "courtyard"}
FIRST = ("1", "A", "A1", "P1", "PAD1")


@dataclass(frozen=True)
class Footprint:
    name: str
    node: Node
    pads: list[Pad]
    shapes: list[Shape]

    @property
    def attributes(self) -> set[str]:
        return set((self.node.get("attr") or NOTHING).values)

    @property
    def soldered(self) -> list[Pad]:
        """Pads on the surface that get solder paste. A test point has none."""
        return [pad for pad in self.pads if pad.kind == "smd" and pad.is_copper and _paste(pad)]

    @property
    def drilled(self) -> list[Pad]:
        """Pads with holes, and the vias below a pad on the surface."""
        return [pad for pad in self.pads if pad.kind == "thru_hole" and pad.number]

    @property
    def for_wires(self) -> list[Pad]:
        """Pads with holes for the wires of a part."""
        on_surface = {pad.number for pad in self.pads if pad.kind == "smd"}
        return [pad for pad in self.drilled if pad.number not in on_surface]

    @property
    def is_part(self) -> bool:
        """And not something that is only on the board, such as a test point or a logo."""
        return bool(self.attributes & {"smd", "through_hole"})

    def on(self, layer: str) -> list[Shape]:
        return [shape for shape in self.shapes if shape.layer == layer]


def _paste(pad: Pad) -> bool:
    return any(layer.endswith(".Paste") for layer in pad.layers)


def _numbers(pads: Iterable[Pad]) -> list[str]:
    return [pad.number for pad in pads]


# --- Texts -----------------------------------------------------------------


@dataclass(frozen=True)
class _Text:
    text: str
    layer: str
    hidden: bool
    size: float
    line: float


def _text(node: Node) -> _Text:
    font = (node.get("effects") or NOTHING).get("font") or NOTHING
    return _Text(
        text=node.values[-1] if node.values else "",
        layer=node.value("layer"),
        hidden=node.says("hide"),
        size=font.numbers("size", (TEXT,))[0],
        line=font.numbers("thickness", (TEXT_LINE,))[0],
    )


def _field(footprint: Footprint, name: str) -> _Text | None:
    field = fields_of(footprint.node).get(name)
    return _text(field) if field else None


# --- What is drawn ---------------------------------------------------------


def _reference(footprint: Footprint) -> Iterator[Finding]:
    text = _field(footprint, "Reference")
    if not footprint.is_part or text is None:
        return
    if text.hidden or text.layer not in (SILK, "B.SilkS"):
        yield Finding("F5.1", "The reference is not on the silkscreen.")
    elif not same(text.size, TEXT) or not same(text.line, TEXT_LINE):
        is_now = f"{mm(text.size)} high with lines of {mm(text.line)}"
        yield Finding(
            "F5.1", f"The reference is {is_now}, instead of {mm(TEXT)} and {mm(TEXT_LINE)}."
        )


def _line_widths(rule: str, layer: str) -> "_Rule":
    def check(footprint: Footprint) -> Iterator[Finding]:
        lines = [shape for shape in footprint.on(layer) if shape.fill == "none"]
        wrong = {
            round(line.width, 3)
            for line in lines
            if not THINNEST - TINY < line.width < THICKEST + TINY
        }
        if wrong:
            text = f"Lines on the {NAMES[layer]} are {mm(*wrong)} wide."
            yield Finding(rule, f"{text} Allowed are 0.1 to 0.15 mm.")

    return check


def _silk_beside_pads(footprint: Footprint) -> Iterator[Finding]:
    silk = footprint.on(SILK)
    open_pads = [
        pad
        for pad in footprint.pads
        if any(layer in ("F.Mask", "*.Mask", "F&B.Mask") for layer in pad.layers)
    ]
    close = [
        pad for pad in open_pads if any(is_near(pad.outline, line, SILK_TO_PAD) for line in silk)
    ]
    text = f"less than {mm(SILK_TO_PAD)} away from the silkscreen."
    yield from about("F5.1", "Pad", _numbers(close), f"is {text}", f"are {text}")


def _fabrication(footprint: Footprint) -> Iterator[Finding]:
    if not footprint.is_part:
        return
    if not footprint.on(FAB):
        yield Finding("F5.2", "There is no outline of the part on the fabrication layer.")
    value = _field(footprint, "Value")
    if value and (value.hidden or value.layer not in (FAB, "B.Fab")):
        yield Finding("F5.2", "The value is not on the fabrication layer.")
    texts = [_text(node) for node in footprint.node.all("fp_text")]
    second = [
        text for text in texts if text.text == "${REFERENCE}" and text.layer in (FAB, "B.Fab")
    ]
    if not second:
        text = "There is no second reference (${REFERENCE}) on the fabrication layer."
        yield Finding("F5.2", text)
    sizes = {text.size for text in [*second, *([value] if value else [])] if not text.hidden}
    if wrong := {size for size in sizes if not SMALLEST_TEXT - TINY < size < TEXT + TINY}:
        text = f"Text on the fabrication layer is {mm(*wrong)} high. Allowed are 0.5 to 1 mm."
        yield Finding("F5.2", text)


# --- The courtyard ---------------------------------------------------------


def _courtyard(footprint: Footprint) -> Iterator[Finding]:
    yard = [shape for shape in footprint.shapes if shape.layer in (YARD, "B.CrtYd")]
    if not yard:
        if footprint.pads and "allow_missing_courtyard" not in footprint.attributes:
            text = "There is no courtyard, so KiCad cannot check the distances."
            yield Finding("F5.3", text)
        return
    if wrong := {round(shape.width, 3) for shape in yard if not same(shape.width, YARD_LINE)}:
        text = f"The courtyard has lines of {mm(*wrong)} instead of {mm(YARD_LINE)}."
        yield Finding("F5.3", text)
    if beside := [point for shape in yard for point in _corners(shape) if not _on_grid(point)]:
        text = f"The courtyard is not on the grid of {mm(YARD_GRID)}, for example {at(beside[0])}."
        yield Finding("F5.3", text)
    if gap := _gap(yard):
        yield Finding("F5.3", f"The courtyard is not closed {at(gap)}.")
    yield from _space(footprint, yard)


def _space(footprint: Footprint, yard: list[Shape]) -> Iterator[Finding]:
    """Whether the pads and the part have enough of it in the courtyard."""
    rooms = [(_room(yard, pad.outline), pad) for pad in footprint.pads if pad.is_copper]
    if beyond := _numbers(pad for room, pad in rooms if room < -TINY):
        reaches, reach = (f"{word} beyond the courtyard." for word in ("reaches", "reach"))
        yield from about("F5.3", "Pad", beyond, reaches, reach)
    elif close := [pad for room, pad in rooms if room < YARD_SPACE - TINY]:
        closest = min(room for room, _ in rooms)
        is_now = f"only {mm(closest)} away from the courtyard. Usual are 0.25 mm."
        yield from about("F5.3", "Pad", _numbers(close), f"is {is_now}", f"are {is_now}")
    room = _room(yard, [point for shape in footprint.on(FAB) for point in shape.points])
    if room < -TINY:
        yield Finding("F5.3", "The part is larger than the courtyard.", must=False)
    elif room < YARD_SPACE - TINY:
        text = f"The part is only {mm(room)} away from the courtyard. Usual are 0.25 mm."
        yield Finding("F5.3", text, must=False)


def _room(yard: list[Shape], points: Iterable[Point]) -> float:
    """The smallest distance to the courtyard, on all four sides."""
    outer = Box.around(point for shape in yard for point in shape.points)
    inner = Box.around(points)
    return min(
        inner.left - outer.left,
        inner.top - outer.top,
        outer.right - inner.right,
        outer.bottom - inner.bottom,
    )


def _corners(shape: Shape) -> list[Point]:
    if not shape.curved:
        return shape.points
    return [] if shape.is_closed else [shape.points[0], shape.points[-1]]


def _on_grid(point: Point) -> bool:
    return all(abs(math.remainder(value, YARD_GRID)) < TINY for value in point)


def _gap(yard: list[Shape]) -> Point | None:
    """Where a line ends and no other one begins."""
    ends = [
        end
        for shape in yard
        if shape.points and not shape.is_closed
        for end in (shape.points[0], shape.points[-1])
    ]
    for index, end in enumerate(ends):
        others = ends[:index] + ends[index + 1 :]
        if not any(math.dist(end, other) < CLOSED for other in others):
            return end
    return None


# --- Drawn twice -----------------------------------------------------------


def _overlaps(footprint: Footprint) -> Iterator[Finding]:
    for layer in dict.fromkeys(shape.layer for shape in footprint.shapes):
        shapes = footprint.on(layer)
        if place := _drawn_twice(shapes):
            name = NAMES.get(layer, f"layer {layer}")
            text = f"Lines on the {name} lie on top of each other, for example {at(place)}."
            yield Finding("F5.4", text, must=False)


def _drawn_twice(shapes: list[Shape]) -> Point | None:
    curves: set[tuple[Point, ...]] = set()
    lines: defaultdict[Point, list[_Piece]] = defaultdict(list)
    for index, shape in enumerate(shapes):
        if shape.curved:
            points = tuple(sorted((round(x, 2), round(y, 2)) for x, y in shape.points))
            if points in curves:
                return shape.points[0]
            curves.add(points)
            continue
        for a, b in pairwise([*shape.points, *(shape.points[:1] if shape.is_closed else ())]):
            if math.dist(a, b) > YARD_GRID:
                # All pieces of one straight line have its direction and distance from the origin.
                turn = math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi
                x, y = math.cos(turn), math.sin(turn)
                line = (round(turn, 3) % round(math.pi, 3), round(a[0] * y - a[1] * x, 3))
                (start, point), (end, _) = sorted((p[0] * x + p[1] * y, p) for p in (a, b))
                lines[line].append(_Piece(start, end, point, index))
    for pieces in lines.values():
        for one, two in pairwise(sorted(pieces)):
            if two.start < one.end - YARD_GRID and one.shape != two.shape:
                return two.point
    return None


class _Piece(NamedTuple):
    start: float  # along the line
    end: float
    point: Point  # where it starts
    shape: int


# --- The type of the footprint ---------------------------------------------


def _type(footprint: Footprint) -> Iterator[Finding]:
    kind, soldered, drilled = footprint.attributes, footprint.soldered, footprint.drilled
    left_out = "exclude_from_pos_files" in kind
    if soldered and not footprint.for_wires and "smd" not in kind and not left_out:
        yield Finding("F6.1", "All pads are on the surface, so its type should be SMD.")
    if drilled and not soldered and "through_hole" not in kind and not left_out:
        yield Finding("F7.1", "All pads have holes, so its type should be through hole.")
    if "smd" in kind:
        words = {
            "board_only": "not in the schematic",
            "exclude_from_pos_files": "not in the position files",
            "exclude_from_bom": "not in the BOM",
        }
        if wrong := [text for name, text in words.items() if name in kind]:
            yield Finding("F6.1", f"It is marked as {listed(wrong)}.")
    elif "through_hole" not in kind and not left_out and not (soldered or drilled):
        text = "It is no part that is placed, so it should be left out of the position files."
        yield Finding("F8.1", text)


def _origin(footprint: Footprint) -> Iterator[Finding]:
    if "smd" in footprint.attributes and footprint.soldered:
        body = Box()
        for shape in footprint.on(FAB):
            body.add(Box.around(shape.points))
        pads = Box.around(point for pad in footprint.soldered for point in pad.outline)
        middles = [box.middle for box in (body, pads) if box]
        if all(math.hypot(*middle) > BESIDE for middle in middles):
            text = f"The middle of the part is not at the origin, but {at(middles[0])}."
            yield Finding("F6.2", text, must=False)
    elif "through_hole" in footprint.attributes:
        first = [pad for pad in footprint.drilled if pad.number in FIRST]
        if first and all(math.hypot(*pad.at) > TINY for pad in first):
            text = f"Pad {first[0].number} is not at the origin, but {at(first[0].at)}."
            yield Finding("F7.2", text, must=False, numbers=(first[0].number,))


# --- Pads ------------------------------------------------------------------


def _surface_pads(footprint: Footprint) -> Iterator[Finding]:
    named = [
        pad for pad in footprint.pads if pad.kind == "smd" and not pad.is_copper and pad.number
    ]
    text = "only an opening for solder paste or in the mask, so it should have no number."
    many = "only openings for solder paste or in the mask, so they should have no number."
    yield from about("F6.3", "Pad", _numbers(named), f"is {text}", f"are {many}")
    sides = [{f"{side}.{layer}" for layer in ("Cu", "Mask", "Paste")} for side in "FB"]
    wrong = [
        pad
        for pad in footprint.pads
        if pad.kind == "smd"
        and pad.is_copper
        and not any(set(pad.layers) <= side for side in sides)
    ]
    text = "on more layers than copper, mask and paste of one side."
    yield from about("F6.3", "Pad", _numbers(wrong), f"is {text}", f"are {text}")
    square = [pad for pad in footprint.soldered if pad.shape == "rect" and not _is_heatsink(pad)]
    text = "rectangular. Rounded corners are better for the solder paste."
    yield from about("F6.3", "Pad", _numbers(square), f"is {text}", f"are {text}", must=False)
    loose = [
        pad for pad in footprint.pads if _is_heatsink(pad) and pad.node.value("zone_connect") != "2"
    ]
    text = "for a heatsink, so the connection to a zone should be solid."
    yield from about("F6.3", "Pad", _numbers(loose), f"is {text}", f"are {text}")


def _is_heatsink(pad: Pad) -> bool:
    return any(item.values[:1] == ["pad_prop_heatsink"] for item in pad.node.all("property"))


def _pads_with_holes(footprint: Footprint) -> Iterator[Finding]:
    wires = footprint.for_wires
    if len({pad.number for pad in wires}) > 2 and not footprint.soldered:
        first = [pad for pad in wires if pad.number in FIRST]
        if first and all(pad.shape in ("circle", "oval") for pad in first):
            text = f"Pad {first[0].number} should be rectangular, so that people find it."
            yield Finding("F7.3", text, must=False, numbers=(first[0].number,))
        others = [
            pad for pad in wires if pad.number not in FIRST and pad.shape in ("rect", "roundrect")
        ]
        text = "rectangular. Only the first one should be."
        yield from about("F7.3", "Pad", _numbers(others), f"is {text}", f"are {text}", must=False)
    closed = [pad for pad in wires if not _is_open(pad)]
    text = "not on all copper layers with an opening in the mask on both sides."
    yield from about("F7.4", "Pad", _numbers(closed), f"is {text}", f"are {text}")
    pasted = [pad for pad in wires if _paste(pad)]
    text = "an opening for solder paste, although it has a hole."
    many = "openings for solder paste, although they have holes."
    yield from about("F7.4", "Pad", _numbers(pasted), f"has {text}", f"have {many}")
    thin = [pad for pad in footprint.drilled if pad.shape != "custom" and _ring(pad) < RING - TINY]
    text = f"less than {mm(RING)} of copper around the hole."
    yield from about("F7.5", "Pad", _numbers(thin), f"has {text}", f"have {text}")
    small = [pad for pad in footprint.drilled if min(pad.hole_size) < HOLE - TINY]
    text = f"smaller than {mm(HOLE)}."
    yield from about("F7.6", "Pad", _numbers(small), f"has a hole {text}", f"have holes {text}")


def _is_open(pad: Pad) -> bool:
    layers = set(pad.layers)
    return "*.Cu" in layers and bool(
        layers & {"*.Mask", "F&B.Mask"} or {"F.Mask", "B.Mask"} <= layers
    )


def _ring(pad: Pad) -> float:
    """The smallest width of the copper around the hole, which can be beside the middle."""
    offset = (pad.node.get("drill") or NOTHING).numbers("offset", (0.0, 0.0))
    return min(
        (size - hole) / 2 - abs(beside)
        for size, hole, beside in zip(pad.size, pad.hole_size, offset, strict=False)
    )


# --- Fields and 3D models --------------------------------------------------


def _fields(footprint: Footprint) -> Iterator[Finding]:
    node = footprint.node
    reference, value = _field(footprint, "Reference"), _field(footprint, "Value")
    if reference and reference.text != "REF**":
        yield Finding("F9.1", f"The reference is “{reference.text}” instead of “REF**”.")
    if value and value.text != footprint.name:
        yield Finding("F9.1", f"The value is “{value.text}” and not the name of the footprint.")
    if not node.value("descr"):
        yield Finding("F9.1", "There is no description.")
    tags = node.value("tags")
    if not tags:
        yield Finding("F9.1", "There are no keywords.", must=False)
    elif marks := sorted(set(tags) & set(",;:")):
        text = f"Keywords are separated by spaces and not by “{'”, “'.join(marks)}”."
        yield Finding("F9.1", text, must=False)
    if node.says("locked"):
        yield Finding("F9.2", "It is locked, so nobody can move it on a board.")
    margins = (
        "clearance",
        "solder_mask_margin",
        "solder_paste_margin",
        "solder_paste_margin_ratio",
    )
    if any(abs(value) > 0 for name in margins for value in node.numbers(name)):
        text = "It has clearances of its own instead of those of the board."
        yield Finding("F9.2", text, must=False)


def _models(footprint: Footprint) -> Iterator[Finding]:
    models = models_of(footprint.node)
    if not models:
        if footprint.is_part:
            yield Finding("F9.3", "There is no 3D model.")
        return
    if any(model.path and not model.name.lower().endswith((".step", ".stp")) for model in models):
        yield Finding("F9.3", "The 3D model is no STEP file.")

    def differs(name: str, usual: float) -> bool:
        return any(
            not same(value, usual)
            for model in models
            for value in (model.node.get(name) or NOTHING).numbers("xyz")
        )

    if differs("scale", 1):
        yield Finding("F9.3", "The 3D model is scaled.")
    if moved := [
        name for name, word in (("moved", "offset"), ("turned", "rotate")) if differs(word, 0)
    ]:
        text = f"The 3D model is {listed(moved)} by the footprint. It should fit without that."
        yield Finding("F9.3", text)


type _Rule = Callable[[Footprint], Iterator[Finding]]

_RULES: tuple[_Rule, ...] = (
    *(_reference, _line_widths("F5.1", SILK), _silk_beside_pads),
    *(_fabrication, _line_widths("F5.2", FAB), _courtyard, _overlaps),
    *(_type, _origin, _surface_pads, _pads_with_holes, _fields, _models),
)


def check_footprint(name: str, text: str) -> list[Finding]:
    node = footprint_in(parse(text))
    footprint = Footprint(name, node, pads_of(node), list(shapes_of(node)))
    found = [*check_name(name), *check_fonts(node)]
    return found + [finding for rule in _RULES for finding in rule(footprint)]
