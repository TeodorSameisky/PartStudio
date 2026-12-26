"""Pads of a footprint: where their copper and their holes are."""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from partstudio.domain.cad.kicad.geometry import Point, Shape, shapes_of
from partstudio.domain.cad.kicad.sexpr import Node, number

NOTHING = Node(0)


@dataclass(frozen=True)
class Pad:
    node: Node
    number: str
    kind: str  # smd, thru_hole, np_thru_hole, connect
    shape: str  # rect, roundrect, circle, oval, trapezoid, custom
    layers: tuple[str, ...]
    at: Point
    angle: float  # degrees, counter-clockwise
    size: Point
    middle: Point  # of the copper, which can be beside the hole
    outline: list[Point]
    hole: list[Point]
    hole_size: Point
    more: list[Shape]  # further copper of a pad with a free shape, around its own centre

    @property
    def on_top(self) -> bool:
        return any(layer in ("F.Cu", "*.Cu", "F&B.Cu") for layer in self.layers)

    @property
    def is_copper(self) -> bool:
        """Not only an opening for solder paste or in the mask."""
        return self.kind != "np_thru_hole" and any(name.endswith(".Cu") for name in self.layers)

    @property
    def has_hole(self) -> bool:
        return min(self.hole_size) > 0


def pads_of(footprint: Node) -> list[Pad]:
    return [_read(node) for node in footprint.all("pad")]


def _read(node: Node) -> Pad:
    x, y, angle = (*node.numbers("at"), 0.0, 0.0, 0.0)[:3]
    width, height = (*node.numbers("size"), 0.0, 0.0)[:2]
    drill = node.get("drill") or NOTHING
    shift_x, shift_y = (*drill.numbers("offset"), 0.0, 0.0)[:2]
    drilled = [number(value) for value in drill.values if value != "oval"] or [0.0]
    wide, high = drilled[0], drilled[-1]
    corners = [(a + shift_x, b + shift_y) for a, b in _corners(node, width, height)]
    around_hole = _rounded(wide / 2, high / 2, min(wide, high) / 2) if min(drilled) > 0 else []
    name, kind, shape, *_ = (*node.values, "", "", "")
    return Pad(
        node=node,
        number=name,
        kind=kind,
        shape=shape,
        layers=tuple((node.get("layers") or NOTHING).values),
        at=(x, y),
        angle=angle,
        size=(width, height),
        middle=turned([(shift_x, shift_y)], (x, y), angle)[0],
        outline=turned(corners, (x, y), angle),
        hole=turned(around_hole, (x, y), angle),
        hole_size=(wide, high),
        more=list(shapes_of(node.get("primitives") or NOTHING)),
    )


def turned(points: Iterable[Point], at: Point, angle: float) -> list[Point]:
    """Points around the centre of a pad, as they lie in the footprint."""
    cos, sin = math.cos(math.radians(-angle)), math.sin(math.radians(-angle))
    return [(at[0] + x * cos - y * sin, at[1] + x * sin + y * cos) for x, y in points]


def _corners(node: Node, width: float, height: float) -> list[Point]:
    """The outline around the pad's own centre. Round shapes get many corners."""
    shape = node.values[2] if len(node.values) > 2 else "rect"
    if shape == "custom":
        shape = (node.get("options") or NOTHING).value("anchor", "circle")
    half_x, half_y = width / 2, height / 2
    short = min(width, height)
    if shape in ("circle", "oval"):
        return _rounded(half_x, half_y, short / 2)
    if shape == "roundrect":
        chamfer = node.get("chamfer")
        return _rounded(
            half_x,
            half_y,
            short * node.numbers("roundrect_rratio", (0.25,))[0],
            cut=short * node.numbers("chamfer_ratio", (0.0,))[0],
            cut_corners=chamfer.values if chamfer else (),
        )
    lean_y, lean_x = 0.0, 0.0
    if shape == "trapezoid":
        lean_y, lean_x = (*node.numbers("rect_delta"), 0.0, 0.0)[:2]
    return [
        (-half_x - lean_x / 2, half_y + lean_y / 2),
        (-half_x + lean_x / 2, -half_y - lean_y / 2),
        (half_x - lean_x / 2, -half_y + lean_y / 2),
        (half_x + lean_x / 2, half_y - lean_y / 2),
    ]


_CORNERS = {
    "top_left": (-1, -1, 180),
    "top_right": (1, -1, 270),
    "bottom_right": (1, 1, 0),
    "bottom_left": (-1, 1, 90),
}


def _rounded(
    half_x: float,
    half_y: float,
    radius: float,
    *,
    cut: float = 0,
    cut_corners: Iterable[str] = (),
) -> list[Point]:
    points: list[Point] = []
    straight = set(cut_corners)
    for corner, (side_x, side_y, first) in _CORNERS.items():
        size = cut if corner in straight else radius
        x, y = side_x * (half_x - size), side_y * (half_y - size)
        steps = 0 if not size else 1 if corner in straight else 8
        for step in range(steps + 1):
            angle = math.radians(first + 90 * step / (steps or 1))
            points.append((x + size * math.cos(angle), y + size * math.sin(angle)))
    return points
