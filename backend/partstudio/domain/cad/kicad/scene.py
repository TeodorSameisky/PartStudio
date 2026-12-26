"""The 3D view of a footprint: a piece of board with its pads, and the models where KiCad puts them.

Reading a STEP file takes a program of its own, Geometer by Wavenumber. It can need seconds and
much memory, so only a job of the worker does it. The result is a file in the format GLB, which
browsers can show.
"""

import json
import math
import subprocess
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from partstudio.core.programs import environment
from partstudio.domain.cad.kicad import embedded
from partstudio.domain.cad.kicad.footprints import Model, footprint_in, models_of
from partstudio.domain.cad.kicad.geometry import Box, Point, shapes_of
from partstudio.domain.cad.kicad.pads import pads_of, turned
from partstudio.domain.cad.kicad.sexpr import Node, parse

SCENE = 1  # to be raised when the views change, so that all are made again
SECONDS = 180  # then the model is too complicated for a view
BOARD, COPPER = 1.6, 0.035  # mm

GREEN, GOLD, WHITE = [0.16, 0.3, 0.24], [0.83, 0.68, 0.36], [0.93, 0.93, 0.93]


class NoView(Exception):
    """There is no 3D view of this footprint, for a reason that people understand."""


@dataclass(frozen=True)
class View:
    content: bytes  # GLB
    size: tuple[float, float, float] | None  # of the first model, in mm


def build_view(text: str) -> View:
    """Draw a footprint with the 3D models in it."""
    node = footprint_in(parse(text))
    files = embedded.files_in(node)
    models = [
        model
        for model in models_of(node)
        if model.is_embedded and model.name in files and not model.node.says("hide")
    ]
    if not models:
        raise NoView("The 3D model is not in the file.")
    with tempfile.TemporaryDirectory(prefix="partstudio-") as folder:
        place = Path(folder)
        definitions, occurrences = [], []
        for number, model in enumerate(models):
            name = f"model{number}.step"
            (place / name).write_bytes(embedded.content_of(files[model.name]))
            definitions.append({"id": name, "step": name, "strip_root": False})
            occurrences.append(
                {"definition": name, "name": model.name, "transform": placement(model)}
            )
        for item in _board(node):
            definitions.append(item)
            occurrences.append({"definition": item["id"], "name": item["id"], "transform": STAY})
        scene = {
            "schema": "geometer.glb_assembly.a0",
            "name": "footprint",
            "definitions": definitions,
            "occurrences": occurrences,
        }
        (place / "scene.json").write_text(json.dumps(scene), encoding="utf-8")
        _geometer("glb-assembly", "scene.json", "scene.glb", folder=place)
        size = _size(place, "model0.step", models[0])
        return View((place / "scene.glb").read_bytes(), size)


def _geometer(*arguments: str, folder: Path) -> None:
    from geometer import executable_path  # only the worker needs it

    try:
        done = subprocess.run(  # noqa: S603  # our own arguments, and no shell
            [str(executable_path()), *arguments],
            cwd=folder,
            env=environment(),
            capture_output=True,
            timeout=SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise NoView("The 3D model is too complicated for a view.") from None
    if done.returncode:
        raise NoView("The 3D model could not be read. Export it as STEP again.")


def _size(folder: Path, name: str, model: Model) -> tuple[float, float, float] | None:
    """Of the model itself, to compare it with the data sheet."""
    _geometer("model-bounds", name, "bounds.json", folder=folder)
    found = json.loads((folder / "bounds.json").read_text(encoding="utf-8"))
    size = found.get("bounds", {}).get("size")
    if not size:
        return None
    x, y, z = (abs(a * b) for a, b in zip(size, _three(model.node, "scale", 1), strict=True))
    return round(x, 2), round(y, 2), round(z, 2)


# --- Where things are ------------------------------------------------------

type Matrix = list[list[float]]

STAY = [1.0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def _three(node: Node, name: str, default: float) -> tuple[float, float, float]:
    inner = node.get(name)
    x, y, z = (inner.numbers("xyz") if inner else ()) or (default, default, default)
    return x, y, z


def _times(first: Matrix, second: Matrix) -> Matrix:
    return [
        [sum(first[row][k] * second[k][column] for k in range(4)) for column in range(4)]
        for row in range(4)
    ]


def _turn(axis: int, degrees: float) -> Matrix:
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    matrix = [[float(row == column) for column in range(4)] for row in range(4)]
    a, b = [(1, 2), (2, 0), (0, 1)][axis]
    matrix[a][a], matrix[a][b], matrix[b][a], matrix[b][b] = cos, -sin, sin, cos
    return matrix


def placement(model: Model) -> list[float]:
    """The same as in KiCad: scaled, turned around x, y and z, then moved. It stands on copper."""
    offset, scale = _three(model.node, "offset", 0), _three(model.node, "scale", 1)
    angles = _three(model.node, "rotate", 0)
    matrix: Matrix = [
        [1, 0, 0, offset[0]],
        [0, 1, 0, offset[1]],
        [0, 0, 1, offset[2] + COPPER],
        [0, 0, 0, 1],
    ]
    for axis in (2, 1, 0):
        matrix = _times(matrix, _turn(axis, -angles[axis]))
    grow: Matrix = [[scale[0], 0, 0, 0], [0, scale[1], 0, 0], [0, 0, scale[2], 0], [0, 0, 0, 1]]
    matrix = _times(matrix, grow)
    return [round(value, 9) for row in matrix for value in row]


# --- The board -------------------------------------------------------------


def _ring(points: Iterable[Point]) -> dict[str, Any]:
    # In a 3D scene y points up, in a footprint it points down.
    return {"points": [[round(x, 4), round(-y, 4)] for x, y in points]}


def _board(node: Node) -> Iterator[dict[str, Any]]:
    """A piece of board with holes, the pads on it, and the print that marks pin 1."""
    box, copper, holes = Box(), [], []
    for pad in pads_of(node):
        box.add(Box.around(pad.outline))
        inner = [_ring(pad.hole)] if pad.hole else []
        holes += inner
        if pad.is_copper and pad.on_top:
            copper.append({"outer": _ring(pad.outline), "holes": inner})
            for shape in pad.more:
                areas = (turned(area, pad.at, pad.angle) for area in shape.areas())
                copper += [{"outer": _ring(area)} for area in areas]
    printed = []
    for shape in shapes_of(node):
        if shape.layer in ("F.Fab", "F.CrtYd"):
            box.add(shape.box)
        if shape.layer == "F.SilkS":
            box.add(shape.box)
            printed += [{"outer": _ring(area)} for area in shape.areas()]
    across = max(box.width, box.height)
    margin = 0.2 + across * 0.08
    edge = [
        (box.left - margin, box.top - margin),
        (box.right + margin, box.top - margin),
        (box.right + margin, box.bottom + margin),
        (box.left - margin, box.bottom + margin),
    ]
    # Pins go through a real board. Under a small SMD part it would only be in the way.
    thickness = BOARD if holes else min(across * 0.08, BOARD)
    yield _slab("board", -thickness, 0, GREEN, [{"outer": _ring(edge), "holes": holes}])
    if copper:
        yield _slab("pads", 0, COPPER, GOLD, copper)
    if printed:
        yield _slab("print", 0, COPPER / 2, WHITE, printed)


def _slab(
    name: str, bottom: float, top: float, color: list[float], shapes: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "id": name,
        "kind": "extrusion",
        "z0_mm": bottom,
        "z1_mm": top,
        "color": color,
        "shapes": shapes,
        "optional": True,
    }
