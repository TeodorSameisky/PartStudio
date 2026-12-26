"""Symbols and footprints as they stand in their files."""

from partstudio.domain.cad.kicad.symbols import Symbol, read_library, take_symbol
from partstudio.domain.cad.models import ItemKind, ItemVersion
from partstudio.platform.files.store import open_file


def read(version: ItemVersion) -> bytes:
    with open_file(version.file) as stream:
        return stream.read()


def symbol_of(version: ItemVersion) -> Symbol:
    return take_symbol(read_library(read(version)), version.item.name)


def text_in(kind: str, name: str, content: bytes) -> str:
    """The symbol in the content, or the whole file of a footprint."""
    if kind == ItemKind.SYMBOL:
        return take_symbol(read_library(content), name).text
    return content.decode()


def text_of(version: ItemVersion) -> str:
    return text_in(version.item.kind, version.item.name, read(version))
