import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from partstudio.core.text import in_natural_order
from partstudio.domain.cad.kicad.geometry import Point
from partstudio.domain.cad.kicad.sexpr import Node, readable_name

MOST = 6  # pins or pads that a text names
TINY = 1e-3  # mm; KiCad itself counts in steps of 1 nm (boards) and 100 nm (schematics)

_ALLOWED = re.compile(r"[A-Za-z0-9_.,+-]+")


@dataclass(frozen=True)
class Finding:
    rule: str  # such as S4.1
    text: str
    must: bool = True  # otherwise the convention only recommends it
    numbers: tuple[str, ...] = ()  # of the pins or pads that it is about

    @property
    def link(self) -> str:
        """To the text of the rule."""
        area = {"G": "general", "S": "symbol", "F": "footprint"}[self.rule[0]]
        group = self.rule.partition(".")[0]
        return f"https://klc.kicad.org/{area}/{group}/{self.rule}/".lower()


def about(
    rule: str, what: str, numbers: Iterable[str], one: str, many: str, *, must: bool = True
) -> Iterator[Finding]:
    """A finding about pins or pads, if there are any. `one` and `many` end the sentence."""
    found = in_natural_order(set(numbers))
    if not found:
        return
    names = [number or "without a number" for number in found]
    if len(found) == 1:
        text = f"{what} {names[0]} {one}"
    else:
        text = f"{what}s {listed(names)} {many}"
    yield Finding(rule, text, must, tuple(number for number in found if number))


def listed(names: Iterable[str]) -> str:
    """A, B and C. Of very many only the first ones."""
    names = list(names)
    if len(names) > MOST + 1:
        names = [*names[:MOST], f"{len(names) - MOST} more"]
    return " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))


def mm(*lengths: float) -> str:
    """2.54 mm, or 0.1 and 0.2 mm"""
    return f"{listed(f'{length:.3f}'.rstrip('0').rstrip('.') for length in sorted(lengths))} mm"


def at(point: Point) -> str:
    return f"at {point[0]:.4g}, {point[1]:.4g} mm"


def same(one: float, other: float) -> bool:
    return abs(one - other) < TINY


# --- For symbols and footprints --------------------------------------------


def check_name(name: str) -> Iterator[Finding]:
    if wrong := sorted(set(_ALLOWED.sub("", readable_name(name)))):
        marks = listed("a space" if mark == " " else f"“{mark}”" for mark in wrong)
        yield Finding("G1.1", f"The name has characters that are not allowed: {marks}.")


def check_fonts(node: Node) -> Iterator[Finding]:
    if fonts := sorted(set(_fonts(node))):
        yield Finding("G1.11", f"There is text in {listed(fonts)} instead of the font of KiCad.")
    if node.says("embedded_fonts"):
        yield Finding("G1.10", "Fonts are embedded in the file.")


def _fonts(node: Node) -> Iterator[str]:
    for item in node.nodes:
        if item.name == "font" and (face := item.value("face")):
            yield face
        yield from _fonts(item)
