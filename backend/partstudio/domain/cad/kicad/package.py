"""The published library: its files, and the package for KiCad's Plugin and Content Manager.

    metadata.json
    symbols/PartStudio.kicad_sym
    footprints/PartStudio.pretty/R_0603.kicad_mod

KiCad unpacks a package and adds its libraries with the prefix PCM_. The Git repository has the
same files, but one for each symbol, so that people can read its history.
"""

import json
from collections.abc import Iterable
from typing import IO, Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from django.conf import settings

from partstudio.domain.cad.kicad.symbols import Symbol, library_file

LIBRARY = "PartStudio"
NICKNAME = f"PCM_{LIBRARY}"
# KiCad recognises a package by it. With another one, it would install the library twice.
IDENTIFIER = "partstudio.library"

FOOTPRINTS = f"footprints/{LIBRARY}.pretty/"
SYMBOLS = f"symbols/{LIBRARY}.kicad_symdir/"  # only in Git; KiCad takes the folder for one library

_ALWAYS = (1980, 1, 1, 0, 0, 0)  # so that the same library always gives the same file


def footprint_path(name: str) -> str:
    return f"{FOOTPRINTS}{name}.kicad_mod"


def symbol_path(name: str) -> str:
    return f"{SYMBOLS}{name}.kicad_sym"


def describe_package(version: str) -> dict[str, Any]:
    """What KiCad shows of the package. The format is KiCad's schema `pcm.v2`."""
    return {
        "name": LIBRARY,
        "description": "The symbols and footprints of all approved parts",
        "description_full": (
            f"PartStudio builds a new version after every approval. The HTTP library {LIBRARY} "
            "adds the parts with their numbers and values."
        ),
        "identifier": IDENTIFIER,
        "type": "library",
        "author": {"name": "PartStudio", "contact": {"web": settings.BASE_URL}},
        "license": "Internal",
        "resources": {},
        "versions": [
            {
                "version": version,
                "status": "stable",
                "kicad_version": f"{settings.KICAD_VERSION}.0",
            }
        ],
    }


def write_package(
    stream: IO[bytes],
    version: str,
    symbols: Iterable[Symbol],
    footprints: Iterable[tuple[str, bytes]],
) -> int:
    """Write the ZIP file and return the size of what is in it."""
    size = 0
    with ZipFile(stream, "w", ZIP_DEFLATED) as package:

        def add(path: str, content: bytes) -> None:
            nonlocal size
            entry = ZipInfo(path, _ALWAYS)
            entry.compress_type, entry.create_system = ZIP_DEFLATED, 3
            entry.external_attr = 0o644 << 16
            package.writestr(entry, content)
            size += len(content)

        add("metadata.json", json.dumps(describe_package(version), indent=2).encode())
        if all_symbols := list(symbols):
            newest = max(symbol.version for symbol in all_symbols)
            texts = (symbol.text for symbol in all_symbols)
            add(f"symbols/{LIBRARY}.kicad_sym", library_file(newest, texts))
        for name, content in footprints:
            add(footprint_path(name), content)
    return size
