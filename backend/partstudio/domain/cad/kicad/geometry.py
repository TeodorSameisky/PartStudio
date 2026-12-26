"""The lines, arcs and areas in symbols and footprints, as paths of an SVG drawing.

Both kinds of file describe them alike: `fp_line`, `gr_line` and `polyline` have the same content.
All sizes are millimetres. In a symbol y points up, in footprints and drawings it points down.
"""

import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import pairwise

from partstudio.domain.cad.kicad.sexpr import Node
from partstudio.domain.cad.kicad.sexpr import number as as_number

type Point = tuple[float, float]


@dataclass
class Box:
    """The smallest rectangle around some points."""

    left: float = math.inf
    top: float = math.inf
    right: float = -math.inf
    bottom: float = -math.inf

    @classmethod
    def around(cls, points: Iterable[Point], margin: float = 0) -> "Box":
        box = cls()
        for x, y in points:
            box.add(cls(x - margin, y - margin, x + margin, y + margin))
        return box

    def add(self, other: "Box") -> None:
        self.left, self.top = min(self.left, other.left), min(self.top, other.top)
        self.right, self.bottom = max(self.right, other.right), max(self.bottom, other.bottom)

    def moved(self, x: float, y: float) -> "Box":
        return Box(self.left + x, self.top + y, self.right + x, self.bottom + y)

    def __bool__(self) -> bool:
        return self.left <= self.right

    def __contains__(self, other: "Box") -> bool:
        return (
            self.left <= other.left
            and self.top <= other.top
            and self.right >= other.right
            and self.bottom >= other.bottom
        )

    @property
    def middle(self) -> Point:
        return (self.left + self.right) / 2, (self.top + self.bottom) / 2

    @property
    def width(self) -> float:
        return max(self.right - self.left, 0)

    @property
    def height(self) -> float:
        return max(self.bottom - self.top, 0)


@dataclass(frozen=True)
class Shape:
    path: str  # as in the attribute `d` of an SVG path
    points: list[Point]  # on the line; curves get many
    width: float = 0  # of the line; 0 if the tool chooses it
    fill: str = "none"  # none, outline (filled in the colour of the line) or background
    layer: str = ""  # only in footprints
    curved: bool = False
    has_line: bool = True  # around an area there can be none

    @property
    def box(self) -> Box:
        return Box.around(self.points, self.width / 2)

    @property
    def is_closed(self) -> bool:
        return self.path.endswith("Z")

    @property
    def is_rectangle(self) -> bool:
        """With sides that are level and upright."""
        box = Box.around(self.points)
        return self.is_closed and all(
            x in (box.left, box.right) and y in (box.top, box.bottom) for x, y in self.points
        )

    def areas(self) -> Iterator[list[Point]]:
        """The same as areas without lines, for a scene in 3D."""
        if self.fill != "none":
            yield self.points
            return
        half = self.width / 2
        for (ax, ay), (bx, by) in pairwise(self.points):
            length = math.hypot(bx - ax, by - ay)
            if length and half:
                x, y = (by - ay) / length * half, (ax - bx) / length * half
                yield [(ax + x, ay + y), (bx + x, by + y), (bx - x, by - y), (ax - x, ay - y)]


def shapes_of(node: Node, *, y_up: bool = False) -> Iterator[Shape]:
    """All shapes directly in a unit of a symbol, a footprint or the primitives of a pad."""
    for item in node.nodes:
        kind = item.name.removeprefix("fp_").removeprefix("gr_")
        if kind in _READERS:
            path, points = _READERS[kind](_Reader(item, -1 if y_up else 1))
            stroke = item.get("stroke") or item
            width = stroke.numbers("width", (0.0,))[0]
            yield Shape(
                path=path,
                points=points,
                width=max(width, 0.0),
                fill=_fill(item),
                layer=item.value("layer"),
                curved=kind in _CURVED,
                has_line=width >= 0,
            )


def _fill(item: Node) -> str:
    fill = item.get("fill")
    if fill is None:
        return "none"
    kind = fill.value("type") or (fill.values[0] if fill.values else "none")
    return {"yes": "outline", "solid": "outline", "color": "background"}.get(
        kind, kind if kind in ("outline", "background") else "none"
    )


@dataclass(frozen=True)
class _Reader:
    node: Node
    sign: int  # -1 turns a symbol upside down, because its y points up

    def point(self, name: str) -> Point:
        x, y = (*self.node.numbers(name), 0.0, 0.0)[:2]
        return x, y * self.sign

    def points(self) -> list[Point]:
        pts = self.node.get("pts")
        found: list[Point] = []
        for item in pts.nodes if pts else ():
            reader = _Reader(item, self.sign)
            if item.name == "arc":
                found += arc_points(reader.point("start"), reader.point("mid"), reader.point("end"))
            elif len(item.values) > 1:
                x, y = as_number(item.values[0]), as_number(item.values[1])
                found.append((x, y * self.sign))
        return found

    def ellipse(self, first: float, last: float) -> list[Point]:
        (x, y), node = self.point("center"), self.node
        major, minor = (
            node.numbers("major_radius", (0.0,))[0],
            node.numbers("minor_radius", (0.0,))[0],
        )
        turned = math.radians(node.numbers("rotation_angle", (0.0,))[0]) * self.sign
        found = []
        for step in range(49):
            angle = math.radians(first + (last - first) * step / 48) * self.sign
            along, across = major * math.cos(angle), minor * math.sin(angle)
            found.append(
                (
                    x + along * math.cos(turned) - across * math.sin(turned),
                    y + along * math.sin(turned) + across * math.cos(turned),
                )
            )
        return found


def points_of(node: Node) -> list[Point]:
    """The corners of an area: `(pts (xy 0 0) (xy 1 0) …)`."""
    return _Reader(node, 1).points()


type _Found = tuple[str, list[Point]]


def number(value: float) -> str:
    """As short as possible: 1.27, 0, -3"""
    shown = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if shown in ("-0", "") else shown


def polygon(points: Iterable[Point], *, closed: bool = True) -> str:
    found = " ".join(f"{number(x)},{number(y)}" for x, y in points)
    return f"M{found}{'Z' if closed else ''}" if found else ""


def _line(reader: _Reader) -> _Found:
    points = [reader.point("start"), reader.point("end")]
    return polygon(points, closed=False), points


def _polyline(reader: _Reader) -> _Found:
    points = reader.points()
    return polygon(points, closed=False), points


def _area(reader: _Reader) -> _Found:
    points = reader.points()
    return polygon(points), points


def _rectangle(reader: _Reader) -> _Found:
    (left, top), (right, bottom) = reader.point("start"), reader.point("end")
    points = [(left, top), (right, top), (right, bottom), (left, bottom), (left, top)]
    return polygon(points[:-1]), points


def circle(x: float, y: float, radius: float) -> str:
    r, across = number(radius), number(2 * radius)
    return f"M{number(x - radius)},{number(y)}a{r},{r} 0 1 0 {across},0a{r},{r} 0 1 0 -{across},0Z"


def _circle(reader: _Reader) -> _Found:
    x, y = reader.point("center")
    radius = reader.node.numbers("radius", (0.0,))[0]
    if not radius:
        end_x, end_y = reader.point("end")
        radius = math.hypot(end_x - x, end_y - y)
    turns = [math.tau * step / 48 for step in range(49)]
    points = [(x + radius * math.cos(turn), y + radius * math.sin(turn)) for turn in turns]
    return circle(x, y, radius), points


def arc_points(start: Point, mid: Point, end: Point, steps: int = 24) -> list[Point]:
    """Points on the arc through three points."""
    (ax, ay), (bx, by), (cx, cy) = start, mid, end
    double = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(double) < 1e-9:  # they lie on a line
        return [start, mid, end]
    a, b, c = ax**2 + ay**2, bx**2 + by**2, cx**2 + cy**2
    x = (a * (by - cy) + b * (cy - ay) + c * (ay - by)) / double
    y = (a * (cx - bx) + b * (ax - cx) + c * (bx - ax)) / double
    radius = math.hypot(ax - x, ay - y)
    first, middle, last = (math.atan2(py - y, px - x) for px, py in (start, mid, end))
    turn = (last - first) % math.tau
    if (middle - first) % math.tau > turn:
        turn -= math.tau
    return [
        (
            x + radius * math.cos(first + turn * step / steps),
            y + radius * math.sin(first + turn * step / steps),
        )
        for step in range(steps + 1)
    ]


def _arc(reader: _Reader) -> _Found:
    points = arc_points(reader.point("start"), reader.point("mid"), reader.point("end"))
    return polygon(points, closed=False), points


def _curve(reader: _Reader) -> _Found:
    points = reader.points()
    if len(points) != 4:
        return polygon(points, closed=False), points
    first, *others = (f"{number(x)},{number(y)}" for x, y in points)
    return f"M{first}C{' '.join(others)}", points


def _ellipse(reader: _Reader) -> _Found:
    points = reader.ellipse(0, 360)
    return polygon(points), points


def _ellipse_arc(reader: _Reader) -> _Found:
    first = reader.node.numbers("start_angle", (0.0,))[0]
    last = reader.node.numbers("end_angle", (360.0,))[0]
    points = reader.ellipse(first, last if last > first else last + 360)
    return polygon(points, closed=False), points


_READERS = {
    "line": _line,
    "polyline": _polyline,
    "poly": _area,
    "rect": _rectangle,
    "rectangle": _rectangle,
    "circle": _circle,
    "arc": _arc,
    "curve": _curve,
    "bezier": _curve,
    "ellipse": _ellipse,
    "ellipse_arc": _ellipse_arc,
}
_CURVED = {"circle", "arc", "curve", "bezier", "ellipse", "ellipse_arc"}
