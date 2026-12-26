"""Whether a drawn line comes too close to a pad."""

import math
from itertools import pairwise

from partstudio.domain.cad.kicad.geometry import Box, Point, Shape
from partstudio.domain.cad.kicad.klc.findings import TINY


def is_near(area: list[Point], shape: Shape, reach: float) -> bool:
    """Whether less than `reach` is between the edge of an area and a line or another area."""
    if not area or not shape.points or not _overlap(Box.around(area, reach), shape.box):
        return False
    corners = [*area, area[0]]
    is_area = shape.fill != "none"
    points = [*shape.points, shape.points[0]] if is_area else shape.points
    if _is_inside(points[0], corners) or (is_area and _is_inside(corners[0], points)):
        return True
    near = reach + shape.width / 2 - TINY
    return any(_between(one, two) < near for one in pairwise(points) for two in pairwise(corners))


def _overlap(one: Box, two: Box) -> bool:
    return (
        one.left <= two.right
        and two.left <= one.right
        and one.top <= two.bottom
        and two.top <= one.bottom
    )


def _between(one: tuple[Point, Point], two: tuple[Point, Point]) -> float:
    """The distance of two lines."""
    if _cross(*one, *two):
        return 0
    return min(
        *(_to_line(point, *two) for point in one),
        *(_to_line(point, *one) for point in two),
    )


def _cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    return _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0


def _side(a: Point, b: Point, c: Point) -> float:
    """Above 0 on one side of the line from a to b, below 0 on the other."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _to_line(point: Point, a: Point, b: Point) -> float:
    x, y = b[0] - a[0], b[1] - a[1]
    square = x * x + y * y
    along = ((point[0] - a[0]) * x + (point[1] - a[1]) * y) / square if square else 0
    along = min(max(along, 0), 1)
    return math.hypot(point[0] - a[0] - along * x, point[1] - a[1] - along * y)


def _is_inside(point: Point, corners: list[Point]) -> bool:
    """The corners end where they begin."""
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in pairwise(corners):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside
