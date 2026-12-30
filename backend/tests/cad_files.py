"""Small files of KiCad for tests, written the way KiCad writes them."""

from collections.abc import Iterable, Mapping
from functools import cache

from geometer.micro_step import StepBody, StepExtrusionProfile, StepRing, build_micro_step

NO_FIELDS: Mapping[str, str] = {}


@cache  # the file has the time in it, so another one would be another model
def step(width: float = 1.6, depth: float = 0.8, height: float = 0.45) -> bytes:
    """A 3D model: a block that stands on the board."""
    x, y = width / 2, depth / 2
    outline = StepRing.from_points([(-x, -y), (x, -y), (x, y), (-x, y)])
    body = StepBody("body", (0.1, 0.1, 0.1), 0.0, height, (StepExtrusionProfile(outline),))
    return build_micro_step(model_name="block", bodies=[body])[0].encode()


def field(name: str, text: str) -> str:
    return (
        f'(property "{name}" "{text}" (at 0 0 0) (show_name no) (do_not_autoplace no) (hide yes)'
        " (effects (font (size 1.27 1.27))))"
    )


def pin(number: str, name: str = "", kind: str = "passive", *, y: float = 0, more: str = "") -> str:
    return (
        f'(pin {kind} line (at -5.08 {y:g} 0) (length 2.54) {more} (name "{name}" (effects (font'
        f' (size 1.27 1.27)))) (number "{number}" (effects (font (size 1.27 1.27)))))'
    )


def symbol(
    name: str = "R",
    pins: Iterable[str] = ("1", "2"),
    *,
    reference: str = "R",
    fields: Mapping[str, str] = NO_FIELDS,
    units: int = 1,
    simulated: bool = True,
    more: str = "",
) -> str:
    """A box with pins. A pin is given by its number, or as the text of `pin`."""
    given = {"Reference": reference, "Value": name, "Footprint": "", "Datasheet": "", **fields}
    drawn = " ".join(
        item if item.startswith("(") else pin(item, y=-2.54 * row) for row, item in enumerate(pins)
    )
    box = (
        "(rectangle (start -2.54 1.27) (end 2.54 -1.27)"
        " (stroke (width 0.254) (type default)) (fill (type background)))"
    )
    parts = " ".join(f'(symbol "{name}_{unit}_1" {drawn})' for unit in range(1, units + 1))
    return (
        f'(symbol "{name}" (exclude_from_sim {"no" if simulated else "yes"})'
        f" (in_bom yes) (on_board yes) {more}"
        f" {' '.join(field(*item) for item in given.items())}"
        f' (symbol "{name}_0_1" {box}) {parts} (embedded_fonts no))'
    )


def derived(name: str, parent: str, fields: Mapping[str, str] = NO_FIELDS) -> str:
    texts = " ".join(field(*item) for item in {"Value": name, **fields}.items())
    return f'(symbol "{name}" (extends "{parent}") {texts})'


def library(*symbols: str, version: int = 20261130, saved_by: str = "11.0") -> bytes:
    return (
        f'(kicad_symbol_lib (version {version}) (generator "kicad_symbol_editor")'
        f' (generator_version "{saved_by}") {" ".join(symbols)})'
    ).encode()


def pad(number: str, x: float = 0, y: float = 0, *, drill: float = 0, more: str = "") -> str:
    if drill:
        kind, layers = "thru_hole oval", f'(drill {drill}) (layers "*.Cu" "*.Mask")'
    else:
        kind = "smd roundrect"
        layers = '(layers "F.Cu" "F.Mask" "F.Paste") (roundrect_rratio 0.25)'
    return f'(pad "{number}" {kind} (at {x} {y}) (size 0.8 0.95) {layers} {more})'


def model(path: str) -> str:
    return f'(model "{path}" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'


def footprint(
    name: str = "R_0603",
    pads: Iterable[str] = ("1", "2"),
    *,
    models: Iterable[str] = (),
    fields: Mapping[str, str] = NO_FIELDS,
    courtyard: bool = True,
    more: str = "",
    version: int = 20261217,
    saved_by: str = "11.0",
    header: bool = True,
) -> bytes:
    """Pads in a row, 1.65 mm apart. Without a header it is a file of KiCad 10."""
    drawn = " ".join(
        item if item.startswith("(") else pad(item, x=round(1.65 * index - 0.825, 3))
        for index, item in enumerate(pads)
    )
    yard = (
        "(fp_rect (start -1.48 -0.73) (end 1.48 0.73) (stroke (width 0.05) (type solid))"
        ' (fill no) (layer "F.CrtYd"))'
    )
    given = {"Reference": "REF**", "Value": name, **fields}
    texts = " ".join(
        f'(property "{key}" "{text}" (at 0 0 0) (layer "F.Fab") (effects (font (size 1 1))))'
        for key, text in given.items()
    )
    saved = f'(version {version}) (generator "pcbnew") (generator_version "{saved_by}")'
    inner = (
        f'(footprint "{name}" {"" if header else saved} (layer "F.Cu") (descr "A footprint")'
        f" (attr smd) {texts} {yard if courtyard else ''} {drawn} {more} (embedded_fonts no)"
        f" {' '.join(model(path) for path in models)})"
    )
    return (f"(kicad_footprint_lib {saved} {inner})" if header else inner).encode()
