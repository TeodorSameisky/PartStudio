"""Footprints: the pads and outlines on a board, and the 3D models that stand on them.

KiCad keeps every footprint in a file of its own (`.kicad_mod`). PartStudio puts the 3D models
into this file, so a footprint is complete and never refers to a folder on somebody's computer.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

from partstudio.core.errors import Invalid
from partstudio.core.text import in_natural_order
from partstudio.domain.cad.kicad import embedded
from partstudio.domain.cad.kicad.geometry import Box, shapes_of
from partstudio.domain.cad.kicad.sexpr import (
    Edit,
    Node,
    Unreadable,
    apply,
    check_version,
    digest,
    fingerprint,
    only_own_fields,
    parse,
    quote,
    read_text,
    unquote,
    without,
)

OLDEST, NEWEST = 20260206, 20261217  # the file formats of KiCad 10 and 11
MOST_PADS = 10_000

KEPT_FIELDS = {"Reference", "Value", "Datasheet", "Description"}
OF_THE_PART = {"Datasheet"}
MODEL_TYPES = (".step", ".stp")

# Every installation of KiCad brings these models along.
_WITH_KICAD = re.compile(r"\$\{(?:KICAD[0-9]*_3DMODEL_DIR|KISYS3DMOD)\}/")
_NAME = re.compile(r'\(footprint\s+"([^"\\]*(?:\\.[^"\\]*)*)"')
_PATH = re.compile(r'\(model\s+"([^"\\]*(?:\\.[^"\\]*)*)"')


@dataclass(frozen=True)
class Footprint:
    name: str
    version: int
    text: str
    left_out: tuple[str, ...] = ()  # the names of fields that belong to a part

    @property
    def content(self) -> bytes:
        return f"{self.text}\n".encode()

    @property
    def fingerprint(self) -> str:
        node = footprint_in(parse(self.text))
        return fingerprint(node, *embedded.checksums(node))


def read_footprint(name: str, content: bytes) -> Footprint:
    """The footprint of a file. Its name is the name of the file, as in KiCad."""
    text = read_text(content)
    if text.startswith("(module"):
        raise Unreadable("This footprint was saved by an old version of KiCad. Save it again.")
    file = parse(text)
    node = footprint_in(file)
    found = _NAME.match(text, node.start)
    if not found:
        raise Unreadable("This is not a footprint of KiCad.")
    version = check_version(file, OLDEST, NEWEST)
    edits, left_out = only_own_fields(text, node, KEPT_FIELDS, OF_THE_PART)
    for title, inner in embedded.files_in(node).items():
        if inner.value("type") not in ("model", "font"):
            edits.append(without(text, inner))
            left_out.append(title)
    edits.append(Edit(found.start(1), found.end(1), quote(name)[1:-1]))
    return Footprint(name, version, apply(text, edits), tuple(left_out))


def name_in(text: str) -> str:
    """What a footprint is called in its text, for those that come without a file name."""
    found = _NAME.search(text)
    return unquote(found[1]) if found else ""


def footprint_in(file: Node) -> Node:
    """KiCad 11 writes a header around the footprint, KiCad 10 wrote it into the footprint."""
    if file.name != "kicad_footprint_lib":
        return file
    footprints = list(file.all("footprint"))
    if len(footprints) != 1:
        raise Unreadable("This file must have exactly one footprint.")
    return footprints[0]


# --- 3D models -------------------------------------------------------------


@dataclass(frozen=True)
class Model:
    """A 3D model of a footprint: a file, or a simple body that KiCad 11 builds itself."""

    path: str  # empty for such a body
    node: Node

    @property
    def name(self) -> str:
        return re.split(r"[/\\]", self.path)[-1]

    @property
    def stem(self) -> str:
        return PurePosixPath(self.name).stem.casefold()

    @property
    def is_embedded(self) -> bool:
        return self.path.startswith(embedded.LINK)

    @property
    def comes_with_kicad(self) -> bool:
        return bool(_WITH_KICAD.match(self.path))


def models_of(node: Node) -> list[Model]:
    return [Model(item.values[0] if item.values else "", item) for item in node.all("model")]


def model_names(text: str) -> set[str]:
    """The names of the 3D models that a footprint uses, without the type of the file."""
    return {model.stem for model in models_of(footprint_in(parse(text))) if model.path}


def with_models(footprint: Footprint, uploads: Mapping[str, bytes]) -> Footprint:
    """Put the 3D models into the footprint. All of them must be there afterwards."""
    text = footprint.text
    node = footprint_in(parse(text))
    models = [model for model in models_of(node) if model.path]
    inside = embedded.files_in(node)
    chosen = _match(models, uploads, {model.path for model in models if _is_there(model, inside)})

    edits = []
    files = {
        name: text[file.start : file.end]
        for name, file in inside.items()
        if file.value("type") == "font"
    }
    for model in models:
        if id(model) in chosen:
            name = chosen[id(model)]
            files[name] = embedded.file_text(name, uploads[name])
            found = _PATH.match(text, model.node.start)
            if found:
                link = quote(embedded.LINK + name)[1:-1]
                edits.append(Edit(found.start(1), found.end(1), link))
        elif model.is_embedded:
            file = inside[model.name]
            files[model.name] = text[file.start : file.end]
    if not uploads and files.keys() == inside.keys():
        return footprint
    edits += [without(text, block) for block in node.all("embedded_files")]
    added = []
    if uploads and not models:
        name = next(iter(uploads))
        files[name] = embedded.file_text(name, uploads[name])
        added.append(_model_text(name))
    if files:
        added.insert(0, embedded.block(list(files.values())))
    if added:
        at = models[0].node.start if models else node.end - 1
        lead = "" if models else "\t"
        edits.append(Edit(at, at, lead + "\n\t".join(added) + ("\n\t" if models else "\n")))
    return replace(footprint, text=apply(text, edits))


def _is_there(model: Model, inside: Mapping[str, Node]) -> bool:
    return model.comes_with_kicad or (model.is_embedded and model.name in inside)


def _match(models: list[Model], uploads: Mapping[str, bytes], there: set[str]) -> dict[int, str]:
    """Which upload belongs to which model: by the name, or because there is no other."""
    for name, content in uploads.items():
        if not content.lstrip()[:20].startswith(b"ISO-10303-21"):
            raise Invalid(f"{name} is not a STEP file.")
    chosen = {
        id(model): name
        for name in uploads
        for model in models
        if model.stem == PurePosixPath(name).stem.casefold()
    }
    left = [name for name in uploads if name not in chosen.values()]
    free = [model for model in models if id(model) not in chosen]
    wanted = [model for model in free if model.path not in there]
    if len(left) == 1 and len(wanted or free) == 1:
        chosen[id((wanted or free)[0])] = left.pop()
        wanted = []
    if left and (models or len(left) > 1):
        raise Invalid(f"The footprint does not say where {left[0]} belongs. Add it in KiCad.")
    if wanted:
        raise Invalid(
            f"The footprint uses the 3D model {wanted[0].name}. "
            "Upload it as a STEP file together with the footprint."
        )
    return chosen


def _model_text(name: str) -> str:
    return (
        f"(model {quote(embedded.LINK + name)}\n\t\t(offset\n\t\t\t(xyz 0 0 0)\n\t\t)"
        "\n\t\t(scale\n\t\t\t(xyz 1 1 1)\n\t\t)\n\t\t(rotate\n\t\t\t(xyz 0 0 0)\n\t\t)\n\t)"
    )


# --- What is in it ---------------------------------------------------------


def footprint_facts(text: str) -> dict[str, Any]:
    """What the pages, the checks and the interfaces to KiCad need to know."""
    node = footprint_in(parse(text))
    pads = list(node.all("pad"))
    if len(pads) > MOST_PADS:
        raise Unreadable("This footprint has too many pads.")
    inside = embedded.files_in(node)
    kinds = Counter(pad.values[1] for pad in pads if len(pad.values) > 1 and pad.values[0])
    numbered = {pad.values[0] for pad in pads if pad.values and pad.values[0]}
    return {
        "description": node.value("descr"),
        "keywords": node.value("tags"),
        "pads": in_natural_order(numbered),
        "smd": kinds["smd"] + kinds["connect"],
        "through_hole": kinds["thru_hole"],
        "holes": sum(pad.values[1:2] == ["np_thru_hole"] for pad in pads),
        "pitch": _pitch(pads),
        "size": _size(node, "F.CrtYd"),
        "body": _size(node, "F.Fab"),
        "models": [
            {
                "name": model.name or "Simple body",
                "inside": model.is_embedded and model.name in inside,
                "with_kicad": model.comes_with_kicad,
                "hidden": model.node.says("hide"),
                "digest": _digest_of(model, inside),
            }
            for model in models_of(node)
        ],
        "pads_digest": digest(pads),
    }


def _digest_of(model: Model, inside: Mapping[str, Node]) -> str:
    """The same if it is the same model in the same place."""
    file = inside.get(model.name) if model.is_embedded else None
    content = embedded.content_of(file) if file else model.path.encode()
    return digest([model.node], hashlib.sha256(content).hexdigest())


def _size(node: Node, layer: str) -> list[float] | None:
    box = Box()
    for shape in shapes_of(node):
        if shape.layer == layer:
            box.add(Box.around(shape.points))  # to the middle of the line
    return [round(box.width, 3), round(box.height, 3)] if box else None


def _pitch(pads: list[Node]) -> float | None:
    """The smallest distance between two pads with different numbers, from three pads on."""
    places: list[tuple[float, float, str]] = []
    for pad in pads:
        if pad.values and pad.values[0]:
            x, y = (*pad.numbers("at"), 0.0, 0.0)[:2]
            places.append((x, y, pad.values[0]))
    places.sort()
    if len({number for *_, number in places}) < 3:
        return None
    best = float("inf")
    for index, (x, y, number) in enumerate(places):
        for other_x, other_y, other in places[index + 1 :]:
            if other_x - x >= best:
                break
            distance = ((other_x - x) ** 2 + (other_y - y) ** 2) ** 0.5
            if other != number and distance:
                best = min(best, distance)
    return round(best, 3)
