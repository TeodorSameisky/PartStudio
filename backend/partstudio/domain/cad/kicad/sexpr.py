"""KiCad's files are nested lists: `(pad "1" smd rect (at 0 0) (size 1 1))`.

A node knows where it stands in the text. So a change replaces only the piece it concerns, and
everything else stays exactly as KiCad wrote it.
"""

import hashlib
import json
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings

from partstudio.core.errors import Invalid

KNOWN_VERSION = 11  # of KiCad, whose file formats are known here
DEEPEST = 40  # KiCad itself needs about ten levels

# Embedded files stand between bars. The last alternative makes every other character an error.
_TOKENS = re.compile(
    r"""(?P<open>\()|(?P<close>\))
    |"(?P<text>[^"\\]*(?:\\.[^"\\]*)*)"
    |\|(?P<data>[^|]*)\|
    |(?P<word>[^\s()"|]+)
    |(?P<wrong>\S)""",
    re.VERBOSE | re.DOTALL,
)
_BRACKETS = re.compile(r'[()]|"[^"\\]*(?:\\.[^"\\]*)*"|\|[^|]*\||["|]', re.DOTALL)
_ESCAPES = re.compile(r"\\(.)", re.DOTALL)
_FIELD = re.compile(
    r'\(property\s+(?:private\s+)?"[^"\\]*(?:\\.[^"\\]*)*"\s+"([^"\\]*(?:\\.[^"\\]*)*)"',
    re.DOTALL,
)
_MEANING = {"n": "\n", "r": "\r", "t": "\t"}
# In names KiCad writes some characters in its own way.
_MARKS = {"slash": "/", "backslash": "\\", "colon": ":", "lt": "<", "gt": ">", "dblquote": '"'}
_MARKED = re.compile(rf"\{{({'|'.join(_MARKS)})\}}")


class Unreadable(Invalid):
    """The file is damaged, or it is no file of KiCad."""


@dataclass(slots=True)
class Node:
    """One list: its name, the values behind it and the lists in it."""

    start: int
    end: int = 0
    name: str = ""
    values: list[str] = field(default_factory=list)
    nodes: list["Node"] = field(default_factory=list)

    def all(self, *names: str) -> Iterator["Node"]:
        return (node for node in self.nodes if node.name in names)

    def get(self, name: str) -> "Node | None":
        return next(self.all(name), None)

    def value(self, name: str, default: str = "") -> str:
        """The first value of a list in this one: `10` for `(width 10)`."""
        node = self.get(name)
        return node.values[0] if node and node.values else default

    def numbers(self, name: str, default: tuple[float, ...] = ()) -> tuple[float, ...]:
        """All numbers of a list in this one, such as `(at 1 2 90)`."""
        node = self.get(name)
        return tuple(map(number, node.values)) if node and node.values else default

    def says(self, name: str, *, default: bool = False) -> bool:
        """`(hide yes)`, or only `hide` as older versions wrote it."""
        if node := self.get(name):
            return not node.values or node.values[0] == "yes"
        return name in self.values or default


def number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise Unreadable(f"“{text[:40]}” is not a number.") from None
    if not -1e6 < value < 1e6:  # also refuses "nan" and "inf"
        raise Unreadable(f"{text[:40]} is too large.")
    return value


def unquote(text: str) -> str:
    if "\\" not in text:
        return text
    return _ESCAPES.sub(lambda found: _MEANING.get(found[1], found[1]), text)


def readable_name(name: str) -> str:
    """`74LS00{slash}A` is 74LS00/A."""
    return _MARKED.sub(lambda mark: _MARKS[mark[1]], name)


def quote(text: str) -> str:
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text.replace("\n", "\\n").replace("\r", "\\r") + '"'


def parse(text: str) -> Node:
    """Read the only list of a text."""
    root = Node(0)
    open_nodes = [root]
    for found in _TOKENS.finditer(text):
        node = open_nodes[-1]
        kind = found.lastgroup
        if kind == "open":
            if len(open_nodes) > DEEPEST:
                raise Unreadable("This is not a file of KiCad.")
            child = Node(found.start())
            node.nodes.append(child)
            open_nodes.append(child)
        elif kind == "close":
            if node is root:
                break
            node.end = found.end()
            open_nodes.pop()
        elif kind == "wrong" or node is root:
            break
        else:
            value = found[kind or 0]
            if kind == "text":
                value = unquote(value)
            if node.name or node.values or kind != "word":
                node.values.append(value)
            else:
                node.name = value
    else:
        if len(open_nodes) == 1 and len(root.nodes) == 1:
            return root.nodes[0]
    raise Unreadable("This file is damaged, or it is no file of KiCad.")


def pieces(text: str) -> Iterator[str]:
    """The lists directly in the only list of a text, without reading what is in them.

    A library can have thousands of symbols of which only one is needed.
    """
    depth = start = end = 0
    for found in _BRACKETS.finditer(text):
        mark, end = found[0], found.end()
        if mark == "(":
            depth += 1
            if depth == 2:
                start = found.start()
        elif mark == ")":
            depth -= 1
            if depth == 1:
                yield text[start:end]
            if depth <= 0:
                break
        elif len(mark) == 1:
            break
    if depth or not end or text[end:].strip():
        raise Unreadable("This file is damaged, or it is no file of KiCad.")


@dataclass(frozen=True)
class Edit:
    """Replace a piece of the text. If start and end are equal, something is added."""

    start: int
    end: int
    text: str


def without(text: str, node: Node) -> Edit:
    """Remove a list together with the line break and the spaces before it."""
    start = node.start
    while start and text[start - 1] in " \t\n":
        start -= 1
    return Edit(start, node.end, "")


def apply(text: str, edits: Iterable[Edit]) -> str:
    """Do all edits at once. They refer to the text before any of them."""
    for edit in sorted(edits, key=lambda item: item.start, reverse=True):
        text = text[: edit.start] + edit.text + text[edit.end :]
    return text


# --- What symbols and footprints have in common ----------------------------


def read_text(content: bytes) -> str:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Unreadable("This is no file of KiCad.") from None
    return text.replace("\r\n", "\n").strip()


def check_version(node: Node, oldest: int, newest: int) -> int:
    """The version of the file format, if everybody's KiCad can read it.

    KiCad 10 is the oldest, because KiCad reads files of older versions in another way. The
    company's own version is the newest, because colleagues could not open the library otherwise.
    """
    text = node.value("version")
    version = int(text) if re.fullmatch(r"[0-9]{8}", text) else 0
    if version < oldest:
        raise Unreadable(
            "This file was saved by an old version of KiCad. "
            f"Open it in KiCad {settings.KICAD_VERSION} and save it again."
        )
    major, _, minor = node.value("generator_version").partition(".")
    if major.isdigit():
        # Version 11.99 is what becomes version 12.
        too_new = int(major) + (minor == "99") > settings.KICAD_VERSION
    else:
        too_new = version > newest and settings.KICAD_VERSION <= KNOWN_VERSION
    if too_new:
        raise Unreadable(
            f"This file was saved by a KiCad newer than {settings.KICAD_VERSION}, "
            "which others could not open."
        )
    return version


# Every KiCad that saves a file writes these anew. Embedded files are compared by their content.
_WRITTEN_ANEW = {"version", "generator", "generator_version", "uuid", "tstamp", "embedded_files"}
# Newer versions also write these when they are off.
_OFF_BY_DEFAULT = {
    "embedded_fonts",
    "duplicate_pad_numbers_are_jumpers",
    "duplicate_pin_numbers_are_jumpers",
    "show_name",
    "do_not_autoplace",
}


def fingerprint(node: Node, *more: str) -> str:
    """The same for files that say the same, whichever KiCad saved them last."""
    return digest(node.nodes, *node.values, *more)


def digest(nodes: Iterable[Node], *more: str) -> str:
    """The same for pieces that say the same, in any order, because KiCad changes it."""
    contents = sorted(json.dumps(_plain(node)) for node in nodes if _says_something(node))
    return hashlib.sha256(json.dumps([contents, more]).encode()).hexdigest()


def _plain(node: Node) -> list[Any]:
    return [
        node.name,
        node.values,
        [_plain(child) for child in node.nodes if _says_something(child)],
    ]


def _says_something(node: Node) -> bool:
    if node.name == "property":
        return bool(node.values and node.values[-1])
    return node.name not in _WRITTEN_ANEW and not (
        node.name in _OFF_BY_DEFAULT and node.values == ["no"]
    )


def fields_of(node: Node) -> dict[str, Node]:
    """The lists `(property "Value" "LM358" …)` by their names."""
    return {item.values[-2]: item for item in node.all("property") if len(item.values) > 1}


def field_text(node: Node, name: str) -> str:
    found = fields_of(node).get(name)
    return found.values[-1].strip() if found else ""


def filled(text: str, item: Node, value: str) -> Edit:
    """Another text in a field, which stays where it is and looks the same."""
    found = _FIELD.match(text, item.start)
    if found is None:
        raise Unreadable("This file is damaged, or it is no file of KiCad.")
    return Edit(found.start(1), found.end(1), quote(value)[1:-1])


def only_own_fields(
    text: str, node: Node, kept: Collection[str], emptied: Collection[str]
) -> tuple[list[Edit], list[str]]:
    """Leave out what a part says, such as its MPN: many parts share one symbol or footprint."""
    edits, left_out = [], []
    for name, item in fields_of(node).items():
        if name in emptied:
            edits.append(filled(text, item, ""))
        elif name not in kept and not name.startswith(("ki_", "Sim.")):
            edits.append(without(text, item))
            left_out.append(name)
    return edits, left_out
