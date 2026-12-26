"""The pictures are checked by eye. Here: that nothing is missing, and that nothing gets in."""

import re
from xml.etree import ElementTree

import pytest

from partstudio.domain.cad.kicad.drawing import Text, draw_footprint, draw_symbol
from partstudio.domain.cad.kicad.geometry import Box
from tests.cad_files import footprint, pad, pin, symbol

SVG = "{http://www.w3.org/2000/svg}"


def read(picture):
    return ElementTree.fromstring(picture.svg)


def texts(picture):
    return ["".join(item.itertext()) for item in read(picture).iter(f"{SVG}text")]


def view(picture):
    return [float(value) for value in read(picture).get("viewBox").split()]


def draw(content):
    return draw_footprint("SO", content.decode())


def test_a_symbol_with_its_pins():
    picture = draw_symbol("U", symbol("U", [pin("1", "VCC"), pin("2", "~{RESET}")]))
    assert sorted(texts(picture)) == ["1", "2", "RESET", "VCC"]
    assert b'text-decoration="overline"' in picture.svg


def test_every_unit_is_drawn():
    one, two = (view(draw_symbol("U", symbol("U", ["1"], units=units))) for units in (1, 2))
    assert two[2] * two[3] > one[2] * one[3] * 1.5
    assert {"A", "B"} <= set(texts(draw_symbol("U", symbol("U", ["1"], units=2))))


def test_a_footprint_with_its_pads():
    picture = draw(footprint("SO", ["1", "2", pad("3", 9, 0, drill=0.8)]))
    assert texts(picture) == ["1", "2", "3"]
    left, _, width, _ = view(picture)
    assert left < -1.48 and left + width > 9.4


@pytest.mark.parametrize(
    ("size", "angle", "number", "written"),
    [
        ((2, 0.6), 0, "1", 0),  # the pads at the sides of a case
        ((0.6, 2), 90, "1", 0),  # the same, turned
        ((0.6, 2), 0, "1", 0),
        ((0.6, 2), 0, "128", -90),  # it would be tiny if it was not on its side
        ((2, 0.6), 90, "128", -90),
        ((2, 0.6), 180, "1", 0),
        ((2, 0.6), 30, "1", -30),
    ],
)
def test_pad_numbers_are_upright_where_they_fit(size, angle, number, written):
    turned = pad(number).replace("(at 0 0)", f"(at 0 0 {angle})")
    picture = draw(
        footprint("SO", [turned.replace("(size 0.8 0.95)", "(size {} {})".format(*size))])
    )
    (text,) = read(picture).iter(f"{SVG}text")
    turn = re.match(r"rotate\((\S+)", text.get("transform", "rotate(0"))
    assert float(turn[1]) == written


def test_text_cannot_become_a_program():
    """A browser shows the pictures only as images, and even then no foreign text is code."""
    evil = "<script>alert(1)</script>"
    more = f'(fp_text user "{evil}" (at 0 0) (layer "F.SilkS") (effects (font (size 1 1))))'
    pictures = [
        draw_symbol(evil, symbol("U", [pin("1", evil)])),
        draw(footprint("SO", [pad(evil[:9])], more=more)),
    ]
    for picture in pictures:
        names = {item.tag.removeprefix(SVG) for item in read(picture).iter()}
        assert names <= {"svg", "title", "style", "g", "path", "text", "tspan"}


@pytest.mark.parametrize(
    "shape",
    [
        "(fp_circle (center 0 0) (end 1 0)",
        "(fp_arc (start 0 0) (mid 1 1) (end 2 0)",
        "(fp_poly (pts (xy 0 0) (xy 1 0) (xy 1 1))",
        "(fp_curve (pts (xy 0 0) (xy 1 0) (xy 1 1) (xy 2 2))",
        "(fp_line (start 0 0) (end 3 3)",
    ],
)
def test_shapes(shape):
    drawn = f'{shape} (stroke (width 0.1) (type solid)) (fill no) (layer "F.SilkS"))'
    before, after = (draw(footprint("SO", more=more)).svg for more in ("", drawn))
    assert len(re.findall(b"<path", after)) == len(re.findall(b"<path", before)) + 1


def test_an_area_without_an_outline():
    """KiCad writes a width below zero for that."""
    drawn = symbol("U", ["1"]).replace("(stroke (width 0.254)", "(stroke (width -25.4)")
    assert drawn != symbol("U", ["1"])
    picture = read(draw_symbol("U", drawn))
    (area,) = (item for item in picture.iter(f"{SVG}path") if "area" in item.get("class"))
    assert area.get("class") == "ink area bare" and area.get("stroke-width") is None


def test_nothing_to_draw():
    assert view(draw(footprint("SO", [], courtyard=False)))[2] > 0
    assert draw_symbol("U", '(symbol "U")').svg.startswith(b"<svg")


# --- Where the pins and pads are -------------------------------------------


def places(picture):
    """How many places every pin or pad has. All of them have to be inside the picture."""
    assert all(place.box in picture.view for found in picture.spots.values() for place in found)
    return [(*numbers, len(found)) for numbers, found in picture.spots.items()]


def test_the_places_of_pads():
    picture = draw(footprint("SO", ["2", "1", pad("10", 9, 1, drill=0.8), pad("", 5, 5)]))
    assert places(picture) == [("1", 1), ("2", 1), ("10", 1)]
    (place,) = picture.spots["10",]
    box = place.box
    assert ((box.left + box.right) / 2, (box.top + box.bottom) / 2) == pytest.approx((9, 1))


def test_a_page_can_draw_a_pin_again():
    """What a place is made of is also in the picture itself."""
    pins = [pin("1", "VCC"), pin("2", "~{RESET}", y=-2.54)]
    pictures = [
        draw(footprint("SO", ["1", "2"])),
        draw_symbol("U", symbol("U", pins, units=2)),
    ]
    for picture in pictures:
        svg = picture.svg.decode()
        for found in picture.spots.values():
            for place in found:
                assert "".join(piece.svg() for piece in place.pieces) in svg
                x, y = place.shift
                around = Box()
                for piece in place.pieces:
                    if isinstance(piece, Text):
                        around.add(piece.box.moved(x, y))
                assert around in place.box
    names = [piece.text for piece in pictures[1].spots["2",][0].pieces if isinstance(piece, Text)]
    assert names == ["2", "~{RESET}"]


def test_the_holes_of_a_thermal_pad_belong_to_it():
    large = pad("9").replace("(size 0.8 0.95)", "(size 4 4)")
    holes = [pad("9", x, 0, drill=0.2) for x in (-1, 0, 1)]
    outside = pad("9", 8, 0)
    assert places(draw(footprint("SO", [large, *holes, outside]))) == [("9", 2)]
    on_both_sides = draw(footprint("SO", [pad("1"), pad("1")]))
    assert places(on_both_sides) == [("1", 1)]


def test_the_places_of_pins():
    pins = [pin("10", "OUT"), pin("2", "IN", y=-2.54), pin("[3-5,9]", y=-5.08)]
    assert places(draw_symbol("U", symbol("U", pins))) == [
        ("2", 1),
        ("3", "4", "5", "9", 1),
        ("10", 1),
    ]


def test_a_pin_in_several_units():
    """The units stand side by side, so their pins are not where the file says."""
    picture = draw_symbol("U", symbol("U", ["1"], units=2))
    assert places(picture) == [("1", 2)]
    boxes = [place.box for place in picture.spots["1",]]
    first, second = sorted(boxes, key=lambda box: (box.left, box.top))
    assert first.right < second.left or first.bottom < second.top


def test_hidden_pins_belong_to_the_one_above_them():
    hidden, alone = pin("4", more="(hide yes)"), pin("5", y=-2.54, more="(hide yes)")
    picture = draw_symbol("U", symbol("U", [pin("3", "GND"), hidden, alone]))
    assert places(picture) == [("3", "4", 1)]
