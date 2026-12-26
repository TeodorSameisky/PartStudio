"""The approved library at one moment, ready for the package and for the Git repository."""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, replace

from django.conf import settings
from django.db.models.functions import Lower

from partstudio.domain.cad.contents import read, symbol_of
from partstudio.domain.cad.kicad.package import NICKNAME
from partstudio.domain.cad.kicad.symbols import Symbol, with_footprints_of
from partstudio.domain.cad.models import ItemKind, ItemVersion, LibraryItem, Tool

FORM = 1  # of what is made of the files. After a change here, everything is published again.


@dataclass(frozen=True)
class Published:
    symbols: list[ItemVersion]
    footprints: list[ItemVersion]

    @property
    def is_empty(self) -> bool:
        return not (self.symbols or self.footprints)

    @property
    def checksum(self) -> str:
        """Another one as soon as a symbol or footprint is approved."""
        files = [(one.item.name, one.file_id) for one in (*self.symbols, *self.footprints)]
        state = json.dumps([FORM, settings.KICAD_VERSION, settings.BASE_URL, files])
        return hashlib.sha256(state.encode()).hexdigest()

    def read_symbols(self) -> Iterator[Symbol]:
        """One after the other. Each finds its footprints in the published library."""
        names = [footprint.item.name for footprint in self.footprints]
        for version in self.symbols:
            symbol = symbol_of(version)
            yield replace(symbol, text=with_footprints_of(NICKNAME, names, symbol.text))

    def read_footprints(self) -> Iterator[tuple[str, bytes]]:
        for version in self.footprints:
            yield version.item.name, read(version)


def published(tool: str = Tool.KICAD) -> Published:
    approved = LibraryItem.objects.filter(tool=tool, current__isnull=False)
    found = approved.select_related("current__item", "current__file").order_by(Lower("name"))
    versions = [item.current for item in found if item.current]
    return Published(
        symbols=[one for one in versions if one.item.kind == ItemKind.SYMBOL],
        footprints=[one for one in versions if one.item.kind == ItemKind.FOOTPRINT],
    )
