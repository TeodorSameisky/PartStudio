"""Read uploaded files: which symbols, footprints and 3D models they bring. Changes nothing."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import IO, Any

from partstudio.core.errors import Invalid, NeedsConfirmation
from partstudio.core.text import in_natural_order
from partstudio.domain.cad.kicad.footprints import (
    MODEL_TYPES,
    Footprint,
    footprint_facts,
    model_names,
    read_footprint,
    with_models,
)
from partstudio.domain.cad.kicad.sexpr import readable_name
from partstudio.domain.cad.kicad.symbols import read_library, symbol_facts, take_symbol
from partstudio.domain.cad.models import ItemKind
from partstudio.platform.files.store import MEGABYTE, size_of

LARGEST = 100  # MB for all files of an upload
MOST = 200  # symbols and footprints in one change; nobody can review more at once

SYMBOLS, FOOTPRINTS = ".kicad_sym", ".kicad_mod"

# The names become file names on every computer, parts of links and texts in KiCad.
_FORBIDDEN = re.compile(r'[/\\:*?"<>|%${}\x00-\x1f\x7f]')
_OF_WINDOWS = re.compile(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?", re.IGNORECASE)
_SECOND_DOWNLOAD = re.compile(r" \(\d+\)$")


@dataclass(frozen=True)
class File:
    name: str
    content: bytes


@dataclass(frozen=True)
class Found:
    """A symbol or footprint in the files, in the way PartStudio keeps it."""

    kind: ItemKind
    name: str
    file_name: str
    content: bytes
    fingerprint: str
    facts: Mapping[str, Any]


@dataclass(frozen=True)
class Upload:
    items: list[Found]
    models: dict[str, bytes] = field(default_factory=dict)  # that no footprint here needs


def load(streams: Iterable[tuple[str, IO[bytes]]]) -> list[File]:
    """The uploaded files by name, unless they would fill the memory."""
    streams = list(streams)
    if sum(size_of(stream) for _, stream in streams) > LARGEST * MEGABYTE:
        raise Invalid(f"Upload at most {LARGEST} MB at once.")
    return [File(name, stream.read()) for name, stream in streams]


def read_files(files: Iterable[File], *, single: bool = False, symbol: str = "") -> Upload:
    """Sort the files by what they are.

    A part needs a single symbol and a single footprint. If a file has several symbols, the
    name says which one.
    """
    libraries, footprints, models, problems = [], [], {}, []
    for file in files:
        kind = PurePosixPath(file.name).suffix.lower()
        if kind == SYMBOLS:
            libraries.append(file)
        elif kind == FOOTPRINTS:
            footprints.append(file)
        elif kind in MODEL_TYPES:
            models[PurePosixPath(file.name).name] = file.content
        else:
            problems.append(f"{file.name}: {_what_instead(kind)}")
    if problems:
        raise _all(problems)
    if single and len(footprints) > 1:
        raise Invalid("There is only one footprint to choose. Upload only this one.")
    items = _symbols(libraries, single=single, wanted=symbol)
    drawn, left = _footprints(footprints, models)
    if len(items) + len(drawn) > MOST:
        raise _too_many(len(items) + len(drawn))
    return Upload(items + drawn, left)


def _too_many(count: int) -> Invalid:
    return Invalid(
        f"There are {count} symbols and footprints in these files. "
        f"Upload at most {MOST} at once, so that somebody can review them."
    )


def _what_instead(kind: str) -> str:
    if kind in (".wrl", ".wrz", ".stpz", ".igs", ".iges"):
        return "3D models have to be STEP files."
    if kind in (".lib", ".dcm", ".mod"):
        return "This is from an old version of KiCad. Save it again with the present one."
    if kind == ".zip":
        return "Unpack it first, and upload the files that are in it."
    return "This is no symbol (.kicad_sym), footprint (.kicad_mod) or 3D model (.step)."


def _all(problems: list[str]) -> Invalid:
    """Every problem at once, so that nobody has to try again for each file."""
    return Invalid(problems[0]) if len(problems) == 1 else Invalid(rows=problems)


def check_name(name: str) -> str:
    """Why a symbol or footprint cannot have this name, or nothing."""
    if not name or name != name.strip() or name.endswith("."):
        return "A name cannot be empty, and it cannot begin or end with a space or a dot."
    if len(name) > 100:
        return "A name can have at most 100 characters."
    if found := _FORBIDDEN.search(readable_name(name)):
        mark = f"“{found[0]}”" if found[0].isprintable() else "invisible characters"
        return f"A name cannot contain {mark}, because it is also the name of a file."
    if _OF_WINDOWS.fullmatch(name):
        return "Windows does not allow a file with this name."
    return ""


# --- Symbols ---------------------------------------------------------------


def _symbols(files: list[File], *, single: bool, wanted: str) -> list[Found]:
    libraries = [(file, read_library(file.content)) for file in files]
    names = [name for _, library in libraries for name in library.texts]
    if files and not names:
        raise Invalid(f"There is no symbol in {files[0].name}.")
    if twice := {name for name in names if names.count(name) > 1}:
        raise Invalid(f"The symbol {min(twice)} is in more than one of these files.")
    if files and wanted and wanted not in names:
        raise Invalid(f"There is no symbol {wanted} in {files[0].name}.")
    if single and len(names) > 1 and not wanted:
        raise NeedsConfirmation(
            ["There are several symbols in this file. Which one is for the part?"],
            {"symbols": in_natural_order(names)},
        )
    if len(names) > MOST and not single:
        raise _too_many(len(names))
    found, problems = [], []
    for file, library in libraries:
        for name in library.texts:
            if single and wanted and name != wanted:
                continue
            try:
                if problem := check_name(name):
                    raise Invalid(problem)
                taken = take_symbol(library, name)
                found.append(
                    Found(
                        ItemKind.SYMBOL,
                        name,
                        file.name,
                        taken.content,
                        taken.fingerprint,
                        _facts(symbol_facts(taken.text), taken.left_out),
                    )
                )
            except Invalid as error:
                problems.append(f"{name}: {error}")
    if problems:
        raise _all(problems)
    return found


# --- Footprints and 3D models ----------------------------------------------


def _footprints(
    files: list[File], models: dict[str, bytes]
) -> tuple[list[Found], dict[str, bytes]]:
    """The footprints with their models in them, and the models that are left."""
    found, problems, left = [], [], dict(models)
    for file in files:
        name = _SECOND_DOWNLOAD.sub("", PurePosixPath(file.name).stem)
        try:
            if problem := check_name(name):
                raise Invalid(problem)
            footprint = read_footprint(name, file.content)
            mine = models if len(files) == 1 else _models_for(footprint, models)
            for model in mine:
                left.pop(model, None)
            found.append(found_footprint(with_models(footprint, mine), file.name))
        except Invalid as error:
            problems.append(f"{file.name}: {error}" if len(files) > 1 else str(error))
    if twice := {item.name for item in found if [i.name for i in found].count(item.name) > 1}:
        problems.append(f"The footprint {min(twice)} is there more than once.")
    if files and left:
        problems += [f"{name}: None of the footprints uses this 3D model." for name in left]
    if problems:
        raise _all(problems)
    return found, left


def _models_for(footprint: Footprint, models: Mapping[str, bytes]) -> dict[str, bytes]:
    """Of many models those that this footprint names, or the one with its own name."""
    wanted = model_names(footprint.text) or {footprint.name.casefold()}
    return {
        name: content
        for name, content in models.items()
        if PurePosixPath(name).stem.casefold() in wanted
    }


def found_footprint(footprint: Footprint, file_name: str) -> Found:
    return Found(
        ItemKind.FOOTPRINT,
        footprint.name,
        file_name,
        footprint.content,
        footprint.fingerprint,
        _facts(footprint_facts(footprint.text), footprint.left_out),
    )


def _facts(found: Mapping[str, Any], left_out: Iterable[str]) -> dict[str, Any]:
    """With the names of what belongs to a part and not to the library, such as an MPN."""
    return {**found, "left_out": list(left_out)}
