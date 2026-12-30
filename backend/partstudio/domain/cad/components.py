"""A part as a component that a tool can place at once, without a library on the computer.

Its symbol has the number of the part as its name, and all fields. The footprint comes along,
unless the computer has it already from a package.
"""

from dataclasses import dataclass

from partstudio.domain.cad.catalogue import Entry
from partstudio.domain.cad.contents import read, symbol_of
from partstudio.domain.cad.kicad.package import NICKNAME
from partstudio.domain.cad.kicad.symbols import of_part
from partstudio.domain.cad.models import ItemVersion
from partstudio.domain.parts.numbering import as_name
from partstudio.platform.connections.tool_keys import package_in_use
from partstudio.platform.identity.models import User


@dataclass(frozen=True)
class Piece:
    name: str
    content: bytes


@dataclass(frozen=True)
class Component:
    symbol: Piece  # a library with only this symbol
    footprint: Piece | None  # nothing if the computer has it, or if the part has none


def is_installed(footprint: ItemVersion, person: User) -> bool:
    """Whether this version is in the package on the computer that the person uses."""
    decided, package = footprint.revision.decided_at, package_in_use(person)
    return decided is not None and package is not None and decided < package


# What a schematic shows beside a part that is only tried.
NOT_APPROVED = {"Approval": "Not approved"}


def component_of(entry: Entry, link: str, person: User, *, approved: bool = True) -> Component:
    """`link` is the page about it, which KiCad opens as its datasheet."""
    footprint, name = entry.footprint, as_name(entry.part.kpn)
    mark = {} if approved else NOT_APPROVED
    fields = {
        "Value": entry.value,
        "Footprint": f"{NICKNAME}:{footprint.item.name}" if footprint else "",
        "Datasheet": link,
        "Description": entry.description,
        **entry.fields,
        **mark,
    }
    symbol = of_part(
        symbol_of(entry.symbol),
        name,
        fields,
        footprint.item.name if footprint else "",
        visible=mark,
    )
    copied = None
    if footprint and not is_installed(footprint, person):
        copied = Piece(footprint.item.name, read(footprint))
    return Component(Piece(name, symbol.content), copied)
