"""Draw symbols and footprints as SVG, so that a reviewer needs no KiCad.

The drawings show what has to be checked: pins, pads, outlines and numbers. Names and values of a
single part are left out. The colours follow the light or dark setting of the browser.
"""

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from html import escape
from typing import Literal

from partstudio.core.text import natural_key
from partstudio.domain.cad.kicad.footprints import footprint_in
from partstudio.domain.cad.kicad.geometry import (
    Box,
    Point,
    circle,
    number,
    points_of,
    polygon,
    shapes_of,
)
from partstudio.domain.cad.kicad.pads import Pad, pads_of, turned
from partstudio.domain.cad.kicad.sexpr import Node, parse
from partstudio.domain.cad.kicad.symbols import pin_numbers, unit_letters, units_of

DRAWING = 5  # to be raised when the drawings change, because browsers keep them

THIN = 0.1524  # mm, the line of a symbol without its own width
LETTER = 0.6  # the width of a letter compared to the size of its font
FONT = 1.3  # KiCad's text size is the height of a capital letter
SMALLEST_NUMBERED = 0.15  # mm; the holes under a thermal pad would only repeat its number

STYLE = """
svg{--ink:#171717;--soft:#737373;--area:#f1f1f1;--copper:#c2593f;--back:#4477aa;--on:#fff;
--yard:#8a63c9;font-family:"Segoe UI",system-ui,sans-serif}
@media(prefers-color-scheme:dark){svg{--ink:#ededed;--soft:#949494;--area:#2a2a2a;
--copper:#cf6f56;--back:#5b8fc4;--on:#fff;--yard:#a586dc}}
path{fill:none;stroke-linecap:round;stroke-linejoin:round}
text{fill:var(--ink);text-anchor:middle}
.pin{stroke-linecap:butt}
.ink{stroke:var(--ink)}.ink.full{fill:var(--ink)}.ink.area{fill:var(--area)}
.bare{stroke:none}
.soft{stroke:var(--soft)}.soft.full{fill:var(--soft)}text.soft{fill:var(--soft);stroke:none}
.pale{opacity:.6}
.yard{stroke:var(--yard)}
.copper{fill:var(--copper);fill-rule:evenodd}.back{fill:var(--back);fill-rule:evenodd}
.copper.line{fill:none;stroke:var(--copper)}
.hole{stroke:var(--soft);stroke-width:.06}
.on{fill:var(--on)}.start{text-anchor:start}.end{text-anchor:end}
""".replace("\n", "")

_MARKUP = re.compile(r"([~_^])\{([^{}]*)\}")


@dataclass(frozen=True)
class Line:
    """A line, or an area if it has no width."""

    path: str  # as in the attribute `d` of an SVG path
    style: str
    width: float

    def svg(self) -> str:
        stroke = f' stroke-width="{number(self.width)}"' if self.width else ""
        return f'<path class="{self.style}" d="{self.path}"{stroke}/>'


@dataclass(frozen=True)
class Text:
    text: str
    at: Point
    size: float  # of the font
    angle: float
    style: str

    @property
    def anchor(self) -> Literal["start", "middle", "end"]:
        """Which end of the text is at this point."""
        return "start" if "start" in self.style else "end" if "end" in self.style else "middle"

    @property
    def box(self) -> Box:
        length = len(_MARKUP.sub(r"\2", self.text)) * self.size * LETTER
        before = {"start": 0, "middle": length / 2, "end": length}[self.anchor]
        x, y = math.cos(math.radians(self.angle)), math.sin(math.radians(self.angle))
        ends = [(self.at[0] + x * d, self.at[1] + y * d) for d in (-before, length - before)]
        return Box.around(ends, self.size / FONT / 2)

    def svg(self) -> str:
        x, y = map(number, self.at)
        turn = f' transform="rotate({number(self.angle)} {x} {y})"' if self.angle else ""
        look = f' class="{self.style}"' if self.style else ""
        place = f'x="{x}" y="{y}" dy=".35em" font-size="{number(self.size)}"'
        return f"<text{look} {place}{turn}>{_marked_up(self.text)}</text>"


type Numbers = tuple[str, ...]  # one pin can stand for several pads


@dataclass(frozen=True)
class Place:
    """One of the places where a pin or a pad is, and how it is drawn there."""

    numbers: Numbers
    box: Box
    pieces: list[Line | Text]
    shift: Point = (0, 0)  # of the pieces, not of the box

    def moved(self, x: float, y: float) -> "Place":
        shift = self.shift[0] + x, self.shift[1] + y
        return replace(self, box=self.box.moved(x, y), shift=shift)


@dataclass(frozen=True)
class Drawing:
    svg: bytes
    view: Box  # the part of the plane that the picture shows
    spots: dict[Numbers, list[Place]]  # so that a page can mark a pin; some are drawn twice


@dataclass
class Picture:
    """Pieces of a drawing and the space they need."""

    pieces: list[str] = field(default_factory=list)
    box: Box = field(default_factory=Box)
    places: list[Place] = field(default_factory=list)
    drawn: list[Line | Text] = field(default_factory=list)  # since the last pin or pad

    @contextmanager
    def spot(self, *numbers: str) -> Iterator[None]:
        """What is drawn meanwhile is the pin or pad with these numbers."""
        before, self.box, self.drawn = self.box, Box(), []
        yield
        if self.box and (named := tuple(filter(None, numbers))):
            self.places.append(Place(named, self.box, self.drawn))
        before.add(self.box)
        self.box, self.drawn = before, []

    def _draw(self, piece: Line | Text) -> None:
        self.pieces.append(piece.svg())
        self.drawn.append(piece)

    def path(self, data: str, style: str, width: float = 0) -> None:
        self._draw(Line(data, style, width))

    def write(
        self, text: str, at: Point, size: float, *, angle: float = 0, style: str = ""
    ) -> None:
        """Text around a point, or beside it with the styles `start` and `end`."""
        if text.strip():
            piece = Text(text, at, size * FONT, angle, style)
            self._draw(piece)
            self.box.add(piece.box)

    def add(self, other: "Picture", x: float, y: float) -> None:
        """Another picture with its upper left corner here."""
        right, down = x - other.box.left, y - other.box.top
        shift = f"translate({number(right)} {number(down)})"
        self.pieces.append(f'<g transform="{shift}">{"".join(other.pieces)}</g>')
        self.box.add(other.box.moved(right, down))
        self.places += [place.moved(right, down) for place in other.places]

    def finished(self, title: str, margin: float) -> Drawing:
        box = self.box if self.box else Box(0, 0, 10, 10)
        view = Box(box.left - margin, box.top - margin, box.right + margin, box.bottom + margin)
        area = " ".join(map(number, (view.left, view.top, view.width, view.height)))
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{area}">'
            f"<title>{escape(title)}</title><style>{STYLE}</style>{''.join(self.pieces)}</svg>"
        )
        return Drawing(svg.encode(), view, _spots(self.places))


def _spots(places: Iterable[Place]) -> dict[Numbers, list[Place]]:
    """In the order of the numbers. The holes in a thermal pad are not places of their own."""
    found: defaultdict[Numbers, list[Place]] = defaultdict(list)
    for place in sorted(places, key=lambda place: -place.box.width * place.box.height):
        same = found[place.numbers]
        if not any(place.box in larger.box for larger in same):
            same.append(place)
    return dict(sorted(found.items(), key=lambda item: [natural_key(one) for one in item[0]]))


def _marked_up(text: str) -> str:
    """`~{RESET}` is a word with a line above it."""

    def part(found: re.Match[str]) -> str:
        look = {
            "~": 'text-decoration="overline"',
            "_": 'baseline-shift="sub" font-size="70%"',
            "^": 'baseline-shift="super" font-size="70%"',
        }[found[1]]
        return f"<tspan {look}>{found[2]}</tspan>"

    return _MARKUP.sub(part, escape(text))


def _font_size(node: Node | None, default: float) -> float:
    font = (node.get("effects") or Node(0)).get("font") if node else None
    return font.numbers("size", (default,))[0] if font else default


# --- Symbols ---------------------------------------------------------------


def draw_symbol(name: str, text: str) -> Drawing:
    """All units side by side, the way they are placed in a schematic."""
    symbol = parse(text)
    units = [unit for unit in units_of(symbol) if unit.style <= 1]
    numbers = sorted({unit.number for unit in units if unit.number}) or [0]
    pictures = []
    for wanted in numbers:
        picture = Picture()
        for unit in units:
            if unit.number in (0, wanted):
                _draw_unit(picture, symbol, unit.node)
        if len(numbers) > 1 and picture.box:
            middle = (picture.box.left + picture.box.right) / 2
            picture.write(unit_letters(wanted), (middle, picture.box.top - 1.8), 1.27, style="soft")
        if picture.box:
            pictures.append(picture)
    return _side_by_side(pictures, gap=5).finished(name, margin=1)


def _side_by_side(pictures: list[Picture], gap: float) -> Picture:
    """In rows that together are a little wider than high."""
    sheet, x, y, row = Picture(), 0.0, 0.0, 0.0
    area = sum((item.box.width + gap) * (item.box.height + gap) for item in pictures)
    limit = max([math.sqrt(area * 1.6), *(item.box.width for item in pictures)])
    for picture in pictures:
        if x and x + picture.box.width > limit:
            x, y, row = 0.0, y + row + gap, 0.0
        sheet.add(picture, x, y)
        x, row = x + picture.box.width + gap, max(row, picture.box.height)
    return sheet


def _draw_unit(picture: Picture, symbol: Node, unit: Node) -> None:
    shapes = sorted(shapes_of(unit, y_up=True), key=lambda shape: shape.fill != "background")
    for shape in shapes:
        look = {"none": "ink", "outline": "ink full", "background": "ink area"}[shape.fill]
        if shape.has_line:
            picture.path(shape.path, look, shape.width or THIN)
        elif shape.fill != "none":
            picture.path(shape.path, f"{look} bare")
        picture.box.add(shape.box)
    for item in unit.all("text", "text_box"):
        x, y, angle = (*item.numbers("at"), 0.0, 0.0, 0.0)[:3]
        if item.name == "text":
            angle /= 10  # only here KiCad counts tenths of a degree
        style = _justified(item)
        picture.write(item.values[0], (x, -y), _font_size(item, 1.27), angle=-angle, style=style)
    names, numbers = symbol.get("pin_names"), symbol.get("pin_numbers")
    offset = names.numbers("offset", (0.508,))[0] if names else 0.508
    # KiCad hides the numbers of a resistor. A reviewer needs them, so they are only paler here.
    look = "soft pale" if numbers and numbers.says("hide") else "soft"
    with_name = not (names and names.says("hide"))
    # Older symbols have several pins at the same place, and only one of them can be seen.
    same_place: defaultdict[Point, list[str]] = defaultdict(list)
    for pin in unit.all("pin"):
        same_place[_open_end(pin)] += pin_numbers(pin.value("number"))
    for pin in unit.all("pin"):
        if not pin.says("hide"):
            with picture.spot(*sorted(same_place[_open_end(pin)], key=natural_key)):
                _draw_pin(picture, pin, offset=offset, with_name=with_name, number_look=look)


def _open_end(pin: Node) -> Point:
    x, y = (*pin.numbers("at"), 0.0, 0.0)[:2]
    return x, y


def _justified(item: Node) -> str:
    justify = (item.get("effects") or Node(0)).get("justify")
    words = justify.values if justify else []
    return "start" if "left" in words else "end" if "right" in words else ""


def _draw_pin(
    picture: Picture, pin: Node, *, offset: float, with_name: bool, number_look: str
) -> None:
    x, y, angle = (*pin.numbers("at"), 0.0, 0.0, 0.0)[:3]
    length = pin.numbers("length", (2.54,))[0]
    shape = pin.values[1] if len(pin.values) > 1 else "line"
    along = (round(math.cos(math.radians(angle))), -round(math.sin(math.radians(angle))))
    across = (-along[1], along[0])

    def place(distance: float, aside: float = 0) -> Point:
        """A point beside the pin, counted from its open end."""
        return (
            x + along[0] * distance + across[0] * aside,
            -y + along[1] * distance + across[1] * aside,
        )

    inverted = "inverted" in shape
    line = [place(0), place(length - 1.0 if inverted else length)]
    picture.path(polygon(line, closed=False), "ink pin", THIN)
    picture.box.add(Box.around([place(0), place(length)], THIN / 2))
    if inverted:
        picture.path(circle(*place(length - 0.5), 0.5), "ink", THIN)
    if "clock" in shape:
        corners = [place(length, -0.6), place(length + 0.8), place(length, 0.6)]
        picture.path(polygon(corners, closed=False), "ink", THIN)
    if shape in ("input_low", "clock_low", "output_low"):
        sign = polygon([place(length - 1.2), place(length, -0.8 if y else 0.8)], closed=False)
        picture.path(sign, "ink", THIN)
    if shape == "non_logic":
        for side in (-0.5, 0.5):
            cross = [place(length - 0.5, side), place(length + 0.5, -side)]
            picture.path(polygon(cross, closed=False), "ink", THIN)

    upright = along[0] == 0
    turned = -90.0 if upright else 0.0
    above = -1 if across[1] > 0 or across[0] > 0 else 1  # the side on which text is read
    name, numbers = pin.get("name"), pin.get("number")
    if numbers:
        size = _font_size(numbers, 1.27)
        side = -above if with_name and not offset else above
        middle = place(length / 2, side * (size / 2 + 0.25))
        picture.write(numbers.values[0], middle, size, angle=turned, style=number_look)
    if with_name and name and name.values[0] not in ("", "~"):
        size = _font_size(name, 1.27)
        if offset:
            style = "start" if along[0] > 0 or along[1] < 0 else "end"
            picture.write(name.values[0], place(length + offset), size, angle=turned, style=style)
        else:
            middle = place(length / 2, above * (size / 2 + 0.25))
            picture.write(name.values[0], middle, size, angle=turned)


# --- Footprints ------------------------------------------------------------

_LAYERS = {"F.CrtYd": "yard", "F.Fab": "soft", "F.SilkS": "ink"}


def draw_footprint(name: str, text: str) -> Drawing:
    """Seen from above: pads, silkscreen, the body and the courtyard around it."""
    node, picture = footprint_in(parse(text)), Picture()
    shapes = list(shapes_of(node))
    for zone in node.all("zone"):  # an area without copper, for example around an antenna
        for area in zone.all("polygon"):
            picture.path(polygon(points_of(area)), "yard", 0.05)
            picture.box.add(Box.around(points_of(area)))
    for layer, look in _LAYERS.items():
        if layer == "F.SilkS":
            for pad in pads_of(node):
                with picture.spot(pad.number):
                    _draw_pad(picture, pad)
        for shape in shapes:
            if shape.layer == layer:
                full = " full" if shape.fill != "none" and layer != "F.CrtYd" else ""
                picture.path(shape.path, look + full, shape.width or 0.05)
                picture.box.add(shape.box)
    for item in node.all("fp_text"):
        words, layer = item.values[-1], item.value("layer")
        if layer in ("F.SilkS", "F.Fab") and "${" not in words and not item.says("hide"):
            x, y, angle = (*item.numbers("at"), 0.0, 0.0, 0.0)[:3]
            style = f"{_LAYERS[layer]} {_justified(item)}".removeprefix("ink").strip()
            picture.write(words, (x, y), _font_size(item, 1), angle=-angle, style=style)
    return picture.finished(name, margin=max(picture.box.width, picture.box.height) * 0.03)


def _draw_pad(picture: Picture, pad: Pad) -> None:
    if not pad.is_copper and not pad.hole:
        return
    picture.box.add(Box.around(pad.outline))
    if not pad.is_copper:
        picture.path(polygon(pad.hole), "hole")
        return
    look = "copper" if pad.on_top else "back"
    picture.path(polygon(pad.outline) + polygon(pad.hole), look)
    for shape in pad.more:
        points = turned(shape.points, pad.at, pad.angle)
        filled = shape.fill != "none"
        picture.path(
            polygon(points, closed=filled), look if filled else f"{look} line", shape.width
        )
        picture.box.add(Box.around(points, shape.width / 2))
    if not pad.hole:
        _write_pad_number(picture, pad, pad.middle, pad.size, style="on")
    elif min(pad.hole_size) > SMALLEST_NUMBERED * 3:
        _write_pad_number(picture, pad, pad.at, pad.hole_size)


def _write_pad_number(
    picture: Picture, pad: Pad, at: Point, space: Point, *, style: str = ""
) -> None:
    """As large as it fits, and upright unless the pad is tall and narrow in the picture."""
    if not pad.number or min(space) < SMALLEST_NUMBERED:
        return
    quarters = round(pad.angle / 90)
    width, height = reversed(space) if quarters % 2 else space

    def size(along: float, across: float) -> float:
        return min(across * 0.6, along * 0.8 / (len(pad.number) * LETTER * FONT), 1.2)

    on_its_side = height > width and size(height, width) > 1.5 * size(width, height)
    largest = size(height, width) if on_its_side else size(width, height)
    turn = 90 * quarters - pad.angle - (90 if on_its_side else 0)
    picture.write(pad.number, at, largest, angle=(turn + 90) % 180 - 90, style=style)
