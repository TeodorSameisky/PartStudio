"""Readable names for recorded actions. Every module describes its own when Django starts."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass
class Area:
    """A filter of the audit log: everything about parts, for example."""

    code: str
    name: str
    types: set[str] = field(default_factory=set)


areas: dict[str, Area] = {}
labels: dict[str, str] = {}


def describe(area: str, name: str, *, types: set[str], actions: Mapping[str, str]) -> None:
    """Add a module's words. Several modules can share an area."""
    areas.setdefault(area, Area(area, name)).types |= types
    labels.update(actions)


def label(action: str) -> str:
    return labels.get(action, action)
