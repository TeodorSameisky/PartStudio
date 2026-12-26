"""What is different in a new version of a symbol or footprint, in words for whoever reviews it."""

from collections.abc import Iterable, Mapping
from typing import Any

from partstudio.core.text import in_natural_order

type Facts = Mapping[str, Any]  # of two versions of the same item

MOST = 20  # single pins; beyond that it is another symbol
ONLY_DRAWING = "Only the drawing is different."


def differences(before: Facts, after: Facts) -> list[str]:
    found = _of_symbol(before, after) if "pins" in after else _of_footprint(before, after)
    return found or [ONLY_DRAWING]


def _of_symbol(before: Facts, after: Facts) -> list[str]:
    old, new = _pins(before), _pins(after)
    changed = [
        f"Pin {number} was {was} and is now {now}."
        for number in in_natural_order(old.keys() & new.keys())
        for was, now in [_different(old[number], new[number])]
        if was != now
    ]
    if len(changed) > MOST:
        changed = [*changed[:MOST], f"{len(changed) - MOST} more pins are different."]
    return [
        *_added_and_removed("pin", old, new),
        *changed,
        *_was_and_is("reference letter", before["reference"], after["reference"]),
        *_was_and_is("number of units", before["units"], after["units"]),
        *_was_and_is("description", before["description"], after["description"]),
    ]


def _pins(symbol: Facts) -> dict[str, tuple[str, str]]:
    """Name and type of every pin by its number."""
    return {
        pin["number"]: (pin["name"], pin["type"].replace("_", " "))
        for pin in symbol["pins"]
        if pin["number"]
    }


def _different(old: tuple[str, str], new: tuple[str, str]) -> tuple[str, str]:
    """Only what differs: the name, the type, or both."""
    if old[0] == new[0]:
        return old[1], new[1]
    if old[1] == new[1]:
        return old[0] or "without a name", new[0] or "without a name"
    return f"{old[0]} ({old[1]})".strip(), f"{new[0]} ({new[1]})".strip()


def _of_footprint(before: Facts, after: Facts) -> list[str]:
    old, new = dict.fromkeys(before["pads"]), dict.fromkeys(after["pads"])
    found = _added_and_removed("pad", old, new)
    if not found and before["pads_digest"] != after["pads_digest"]:
        found.append("Pads have another size, shape or place.")
    return [
        *found,
        *_was_and_is("courtyard", _size(before["size"]), _size(after["size"])),
        *_of_models(before["models"], after["models"]),
        *_was_and_is("description", before["description"], after["description"]),
    ]


def _of_models(before: list[Facts], after: list[Facts]) -> list[str]:
    old, new = _names(before), _names(after)
    if old != new:
        if not old:
            return [f"It has a 3D model now: {new}."]
        return [f"The 3D model was {old} and is now {new or 'gone'}."]
    if [model["digest"] for model in before] != [model["digest"] for model in after]:
        return ["The 3D model is different, or it stands in another place."]
    return []


def _names(models: Iterable[Facts]) -> str:
    return ", ".join(model["name"] for model in models)


def _size(size: list[float] | None) -> str:
    return f"{size[0]:g} × {size[1]:g} mm" if size else ""


def _added_and_removed(word: str, old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    def listed(numbers: Iterable[str], known: Mapping[str, Any]) -> str:
        names = [
            f"{number} {known[number][0]}".strip() if known[number] else number
            for number in in_natural_order(numbers)
        ]
        more = f" and {len(names) - MOST} more" if len(names) > MOST else ""
        return ", ".join(names[:MOST]) + more

    added, removed = new.keys() - old.keys(), old.keys() - new.keys()
    found = []
    if added:
        found.append(f"New {word}{'s' if len(added) > 1 else ''}: {listed(added, new)}.")
    if removed:
        found.append(f"Removed {word}{'s' if len(removed) > 1 else ''}: {listed(removed, old)}.")
    return found


def _was_and_is(what: str, before: Any, after: Any) -> list[str]:
    if before == after:
        return []
    if not before:
        return [f"The {what} is new: {after}."]
    return [f"The {what} was {before} and is now {after or 'empty'}."]
