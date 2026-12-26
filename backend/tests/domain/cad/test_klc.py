"""One symbol and two footprints that follow the convention, and then one mistake at a time."""

import pytest

from partstudio.domain.cad.checks import check_convention
from partstudio.domain.cad.kicad.klc import check_footprint, check_symbol
from partstudio.domain.cad.kicad.klc.findings import listed
from partstudio.domain.cad.uploads import File
from tests import world
from tests.cad_files import library

TEXT = "(effects (font (size 1.27 1.27)))"
BUFFER = f"""(symbol "Buffer"
  (pin_names (offset 0.508))
  (property "Reference" "U" (at 5.08 6.35 0) {TEXT})
  (property "Value" "Buffer" (at 5.08 -6.35 0) {TEXT})
  (property "Footprint" "" (at 0 0 0) (hide yes) {TEXT})
  (property "Datasheet" "" (at 0 0 0) (hide yes) {TEXT})
  (symbol "Buffer_0_1"
    (rectangle (start -5.08 5.08) (end 5.08 -5.08) (stroke (width 0.254)) (fill (type background)))
  )
  (symbol "Buffer_1_1"
    (pin input line (at -7.62 2.54 0) (length 2.54) (name "A" {TEXT}) (number "1" {TEXT}))
    (pin input line (at -7.62 -2.54 0) (length 2.54) (name "~{{OE}}" {TEXT}) (number "2" {TEXT}))
    (pin power_in line (at 0 -7.62 90) (length 2.54) (name "GND" {TEXT}) (number "3" {TEXT}))
    (pin output line (at 7.62 0 180) (length 2.54) (name "Y" {TEXT}) (number "4" {TEXT}))
    (pin power_in line (at 0 7.62 270) (length 2.54) (name "VCC" {TEXT}) (number "5" {TEXT}))
    (pin no_connect line (at 5.08 2.54 180) (length 2.54) (hide yes)
      (name "NC" {TEXT}) (number "6" {TEXT}))
  )
  (embedded_fonts no)
)"""

FONT = "(effects (font (size 1 1) (thickness 0.15)))"
DRAWN = f"""
  (layer "F.Cu")
  (descr "A small part")
  (tags "small part")
  (property "Reference" "REF**" (at 0 -2.5 0) (layer "F.SilkS") {FONT})
  (property "Value" "Part" (at 0 7.5 0) (layer "F.Fab") {FONT})
  (fp_text user "${{REFERENCE}}" (at 0 0 90) (layer "F.Fab") {FONT})
  (fp_line (start -0.65 -1.56) (end 0.65 -1.56) (stroke (width 0.12)) (layer "F.SilkS"))
  (fp_rect (start -0.65 -1.45) (end 0.65 1.45) (stroke (width 0.1)) (fill no) (layer "F.Fab"))
  (fp_rect (start -1.92 -1.7) (end 1.92 1.7) (stroke (width 0.05)) (fill no) (layer "F.CrtYd"))
  (embedded_fonts no)
  (model "part.step" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))"""
SMALL = f"""(footprint "Part" {DRAWN}
  (attr smd)
  (pad "1" smd roundrect (at -0.94 -0.95) (size 1.47 0.6) (layers "F.Cu" "F.Mask" "F.Paste"))
  (pad "2" smd roundrect (at -0.94 0.95) (size 1.47 0.6) (layers "F.Cu" "F.Mask" "F.Paste"))
  (pad "3" smd roundrect (at 0.94 0) (size 1.47 0.6) (layers "F.Cu" "F.Mask" "F.Paste"))
)"""
HEADER = f"""(footprint "Part" {DRAWN.replace("1.92 1.7", "1.92 6.78")}
  (attr through_hole)
  (pad "1" thru_hole rect (at 0 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))
  (pad "2" thru_hole circle (at 0 2.54) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))
  (pad "3" thru_hole circle (at 0 5.08) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask"))
)"""


def changed(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def said(findings):
    """Only recommendations end with a question mark here."""
    return [f"{one.rule} {one.text}{'' if one.must else '?'}" for one in findings]


def test_what_follows_the_convention():
    assert said(check_symbol("Buffer", BUFFER)) == []
    assert said(check_footprint("Part", SMALL)) == []
    assert said(check_footprint("Part", HEADER)) == []


def test_a_body_without_an_outline():
    assert said(check_symbol("Buffer", changed(BUFFER, "(width 0.254)", "(width -0.0254)"))) == []


def test_an_isolator_has_a_supply_on_each_side():
    more = f"""(pin power_in line (at 7.62 -2.54 180) (length 2.54)
      (name "GND2" {TEXT}) (number "7" {TEXT}))"""
    drawn = changed(BUFFER, "(at 0 -7.62 90)", "(at -7.62 0 0)")
    drawn = changed(drawn, "(pin output", f"{more} (pin output")
    assert (
        said(check_symbol("Buffer", changed(drawn, "(at 0 7.62 270)", "(at -7.62 5.08 0)"))) == []
    )


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("(embedded_fonts no)", "(embedded_fonts yes)", "G1.10 Fonts are embedded in the file."),
        (
            f'"U" (at 5.08 6.35 0) {TEXT}',
            '"U" (at 5.08 6.35 0) (effects (font (face "Arial") (size 1.27 1.27)))',
            "G1.11 There is text in Arial instead of the font of KiCad.",
        ),
        (
            "(start -5.08 5.08) (end 5.08 -5.08)",
            "(start -5.08 5.08) (end 5.08 -10.16)",
            "S3.1 The middle of the symbol is not at the origin, but at 0, -2.54 mm.?",
        ),
        (
            f'"U" (at 5.08 6.35 0) {TEXT}',
            '"U" (at 5.08 6.35 0) (effects (font (size 2 2)))',
            "S3.2 The text is not 1.27 mm high: Reference.?",
        ),
        (
            f'"A" {TEXT}',
            '"A" (effects (font (size 0.4 0.4)))',
            "S3.2 Pin 1 has text that is smaller than 0.508 mm.?",
        ),
        (
            "(width 0.254)",
            "(width 0.1)",
            "S3.3 The outline of the body is 0.1 mm wide instead of 0.254 mm.",
        ),
        (
            "(width 0.254)",
            "(width 0)",
            "S3.3 The outline of the body is as wide as the schematic says instead of 0.254 mm.",
        ),
        (
            "(type background)",
            "(type none)",
            "S3.3 The body is not filled with the colour of the background.?",
        ),
        ("(at 7.62 0 180)", "(at 2.54 0 180)", "S3.5 Pin 4 ends inside the body."),
        (
            "(offset 0.508)",
            "(offset 2)",
            "S3.6 The names of the pins are 2 mm away from them. Allowed are 1.27 mm.",
        ),
        (
            "(offset 0.508)",
            "(offset 0.254)",
            "S3.6 The names of the pins are only 0.254 mm away from them. 0.508 mm are better.?",
        ),
        (
            '(symbol "Buffer_1_1"',
            '(symbol "Buffer_1_2" (polyline (pts (xy 0 0) (xy 1 1)))) (symbol "Buffer_1_1"',
            "S3.9 There is a second way to draw it (De Morgan).?",
        ),
        ("(at 7.62 0 180)", "(at 7.62 1 180)", "S4.1 Pin 4 is not on the grid of 2.54 mm."),
        (
            "(at 7.62 0 180) (length 2.54)",
            "(at 7.62 0 180) (length 10.16)",
            "S4.1 Pin 4 is longer than 7.62 mm.",
        ),
        (
            "(at 7.62 0 180) (length 2.54)",
            "(at 7.62 0 180) (length 1.27)",
            "S4.1 The pins have different lengths: 1.27 and 2.54 mm.",
        ),
        ('(number "4"', '(number "1"', "S4.1 Pin 1 is there more than once."),
        ('(name "Y"', '(name ""', "S4.1 Pin 4 has no name.?"),
        (
            '(number "4"',
            '(number "104"',
            "S4.1 Numbers with 3 characters need pins that are 3.81 mm long.?",
        ),
        (
            '(name "A"',
            '(name "A/B/C"',
            "S4.1 Pin 1 has more than two functions in the name."
            " KiCad has alternate functions for that.?",
        ),
        ("(at 0 7.62 270)", "(at -7.62 0 0)", "S4.2 Pin 5 (VCC) should be at the top.?"),
        ("(at 0 -7.62 90)", "(at -7.62 0 0)", "S4.2 Pin 3 (GND) should be at the bottom.?"),
        (
            "(at 7.62 0 180)",
            "(at -7.62 2.54 0)",
            "S4.3 Pins 1 and 4 are on top of each other."
            " “Convert Stacked Pins” in KiCad makes one pin of them.",
        ),
        (
            '(number "6"',
            '(number "[6,7]"',
            "S4.3 Pins 6 and 7 are drawn as one pin, although they are not connected"
            " (Unconnected).",
        ),
        (
            "pin output line",
            "pin unspecified line",
            "S4.4 Pin 4 has no electrical type.?",
        ),
        (
            "pin power_in line (at 0 -7.62 90)",
            "pin passive line (at 0 -7.62 90)",
            "S4.4 Pin 3 (GND) should be of the type “Power input” or “Power output”.",
        ),
        (
            "pin input line (at -7.62 -2.54 0)",
            "pin input inverted (at -7.62 -2.54 0)",
            "S4.4 Pin 2 is inverted twice: by the shape and by the line above the name.",
        ),
        (
            "(at 0 -7.62 90)",
            "(at 0 -7.62 90) (hide yes)",
            "S4.6 Pin 3 is hidden. KiCad connects a hidden power input by its name,"
            " without a wire.",
        ),
        (
            "(at 7.62 0 180)",
            "(at 7.62 0 180) (hide yes)",
            "S4.6 Pin 4 is hidden, but not of the type “Unconnected”.",
        ),
        (
            "(at 5.08 2.54 180)",
            "(at 7.62 2.54 180)",
            "S4.6 Pin 6 is hidden outside of the body, where a wire can touch it unseen.?",
        ),
        (
            '(name "Y"',
            '(name "NC"',
            "S4.6 Pin 4 (NC) should be of the type “Unconnected”.?",
        ),
        (
            "(length 2.54) (hide yes)",
            "(length 2.54)",
            "S4.6 Pin 6 is of the type “Unconnected”, so it should be hidden.?",
        ),
        (
            '(name "~{OE}"',
            '(name "/OE"',
            "S4.7 Pin 2 is active low. Show that by a line above the name: ~{RESET}.?",
        ),
        (
            '"Reference" "U"',
            '"Reference" "IC"',
            "S6.1 The reference “IC” is not one of those in the convention,"
            " such as R, C, D, Q or U.",
        ),
        ('"Reference" "U"', '"Reference" ""', "S6.1 The reference is empty."),
        (
            '"Buffer" (at 5.08 -6.35 0)',
            '"Buffer" (at 5.08 -6.35 0) (hide yes)',
            "S6.2 Value should be visible.",
        ),
        (
            '(property "Datasheet" "" (at 0 0 0) (hide yes)',
            '(property "Datasheet" "" (at 0 0 0)',
            "S6.2 Datasheet should be hidden.",
        ),
    ],
)
def test_symbols(old, new, expected):
    assert expected in said(check_symbol("Buffer", changed(BUFFER, old, new)))


def test_a_symbol_far_from_the_origin():
    far = changed(BUFFER, "(start -5.08 5.08) (end 5.08 -5.08)", "(start 50.8 5.08) (end 60.96 0)")
    assert "S3.1 The middle of the symbol is not at the origin, but at 55.88, 2.54 mm." in said(
        check_symbol("Buffer", far)
    )


def output(unit, number, x):
    return (
        f'(symbol "Buffer_{unit}_1" (polyline (pts (xy 0 0) (xy 1 1))) (pin output line'
        f' (at {x} 0 180) (length 2.54) (name "Z" {TEXT}) (number "{number}" {TEXT})))'
    )


def test_units():
    second = changed(BUFFER, "(embedded_fonts no)", output(2, 7, 20.32))
    assert said(check_symbol("Buffer", second.replace("Buffer_0_1", "Buffer_1_1"))) == [
        "S3.1 The middle of unit B is not at the origin, but at 20.32, 0 mm."
    ]
    shared = BUFFER.replace("Buffer_1_1", "Buffer_0_1")
    shared = changed(shared, "(embedded_fonts no)", f"{output(1, 7, 7.62)} {output(2, 8, 7.62)}")
    supply = "S3.8 Pins 3 and 5 are drawn in every unit. A unit only for the supply is better.?"
    assert supply in said(check_symbol("Buffer", shared))


def test_what_a_resistor_need_not_do():
    """No box, no names, short pins, and half of the grid."""
    resistor = f"""(symbol "R" (pin_names (offset 0) (hide yes))
      (property "Reference" "R" (at 2.54 0 90) {TEXT}) (property "Value" "R" (at 0 0 90) {TEXT})
      (symbol "R_0_1" (rectangle (start -1 -2.54) (end 1 2.54) (stroke (width 0.2))))
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "" {TEXT}) (number "1" {TEXT}))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "" {TEXT}) (number "2" {TEXT}))))"""
    assert said(check_symbol("R", resistor)) == []


def test_a_supply_symbol_has_other_rules():
    supply = changed(BUFFER, "(embedded_fonts no)", "(power global)").replace("(hide yes)", "")
    assert said(check_symbol("Buffer", supply)) == []


def test_names():
    wrong = "G1.1 The name has characters that are not allowed: a space, “(” and “)”."
    assert said(check_symbol("Buffer (3 pins)", BUFFER)) == [wrong]
    assert "“/”" in said(check_symbol("74{slash}LS", BUFFER))[0]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            '(layer "F.SilkS") (eff',
            '(layer "F.Fab") (eff',
            "F5.1 The reference is not on the silkscreen.",
        ),
        (
            '(layer "F.SilkS") (effects (font (size 1 1)',
            '(layer "F.SilkS") (effects (font (size 0.8 0.8)',
            "F5.1 The reference is 0.8 mm high with lines of 0.15 mm, instead of 1 mm and 0.15 mm.",
        ),
        (
            "(width 0.12)",
            "(width 0.2)",
            "F5.1 Lines on the silkscreen are 0.2 mm wide. Allowed are 0.1 to 0.15 mm.",
        ),
        (
            "(start -0.65 -1.56) (end 0.65 -1.56)",
            "(start -0.65 -1.35) (end 0.65 -1.35)",
            "F5.1 Pad 1 is less than 0.1 mm away from the silkscreen.",
        ),
        (
            '(fill no) (layer "F.Fab")',
            '(fill no) (layer "Dwgs.User")',
            "F5.2 There is no outline of the part on the fabrication layer.",
        ),
        (
            "${REFERENCE}",
            "Text",
            "F5.2 There is no second reference (${REFERENCE}) on the fabrication layer.",
        ),
        (
            '(at 0 0 90) (layer "F.Fab") (effects (font (size 1 1)',
            '(at 0 0 90) (layer "F.Fab") (effects (font (size 0.3 0.3)',
            "F5.2 Text on the fabrication layer is 0.3 mm high. Allowed are 0.5 to 1 mm.",
        ),
        (
            '"F.CrtYd"',
            '"Dwgs.User"',
            "F5.3 There is no courtyard, so KiCad cannot check the distances.",
        ),
        (
            "(width 0.05)",
            "(width 0.1)",
            "F5.3 The courtyard has lines of 0.1 mm instead of 0.05 mm.",
        ),
        (
            "(start -1.92 -1.7)",
            "(start -1.925 -1.7)",
            "F5.3 The courtyard is not on the grid of 0.01 mm, for example at -1.925, -1.7 mm.",
        ),
        (
            "(fp_rect (start -1.92 -1.7) (end 1.92 1.7)",
            "(fp_line (start -1.92 -1.7) (end 1.92 1.7)",
            "F5.3 The courtyard is not closed at -1.92, -1.7 mm.",
        ),
        (
            "(start -1.92 -1.7) (end 1.92 1.7)",
            "(start -1.92 -1.7) (end 1.6 1.7)",
            "F5.3 Pad 3 reaches beyond the courtyard.",
        ),
        (
            "(start -1.92 -1.7) (end 1.92 1.7)",
            "(start -1.77 -1.7) (end 1.92 1.7)",
            "F5.3 Pads 1 and 2 are only 0.095 mm away from the courtyard. Usual are 0.25 mm.",
        ),
        (
            "(start -0.65 -1.45) (end 0.65 1.45)",
            "(start -0.65 -1.6) (end 0.65 1.6)",
            "F5.3 The part is only 0.1 mm away from the courtyard. Usual are 0.25 mm.?",
        ),
        (
            "(embedded_fonts no)",
            '(fp_line (start -0.65 0) (end -0.65 1) (stroke (width 0.1)) (layer "F.Fab"))',
            "F5.4 Lines on the fabrication layer lie on top of each other,"
            " for example at -0.65, 0 mm.?",
        ),
        ("(attr smd)", "", "F6.1 All pads are on the surface, so its type should be SMD."),
        (
            "(attr smd)",
            "(attr smd exclude_from_bom exclude_from_pos_files)",
            "F6.1 It is marked as not in the position files and not in the BOM.",
        ),
        (
            '"3" smd roundrect (at 0.94 0) (size 1.47 0.6) (layers "F.Cu" "F.Mask" "F.Paste")',
            '"3" smd roundrect (at 0.94 0) (size 1.47 0.6) (layers "F.Paste")',
            "F6.3 Pad 3 is only an opening for solder paste or in the mask,"
            " so it should have no number.",
        ),
        (
            '"3" smd roundrect (at 0.94 0) (size 1.47 0.6) (layers "F.Cu"',
            '"3" smd roundrect (at 0.94 0) (size 1.47 0.6) (layers "B.Cu" "F.Cu"',
            "F6.3 Pad 3 is on more layers than copper, mask and paste of one side.",
        ),
        (
            '"3" smd roundrect',
            '"3" smd rect',
            "F6.3 Pad 3 is rectangular. Rounded corners are better for the solder paste.?",
        ),
        (
            '"3" smd roundrect',
            '"3" smd rect (property pad_prop_heatsink)',
            "F6.3 Pad 3 is for a heatsink, so the connection to a zone should be solid.",
        ),
        ("REF**", "R1", "F9.1 The reference is “R1” instead of “REF**”."),
        (
            '"Value" "Part"',
            '"Value" "Other"',
            "F9.1 The value is “Other” and not the name of the footprint.",
        ),
        ('(descr "A small part")', "", "F9.1 There is no description."),
        ('(tags "small part")', "", "F9.1 There are no keywords.?"),
        (
            '"small part"',
            '"small, part"',
            "F9.1 Keywords are separated by spaces and not by “,”.?",
        ),
        (
            "(attr smd)",
            "(attr smd) (locked yes)",
            "F9.2 It is locked, so nobody can move it on a board.",
        ),
        (
            "(attr smd)",
            "(attr smd) (clearance 0.2)",
            "F9.2 It has clearances of its own instead of those of the board.?",
        ),
        ("part.step", "part.wrl", "F9.3 The 3D model is no STEP file."),
        ("(scale (xyz 1 1 1))", "(scale (xyz 1 1 2))", "F9.3 The 3D model is scaled."),
        (
            "(offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))",
            "(offset (xyz 0 0 1)) (scale (xyz 1 1 1)) (rotate (xyz -90 0 0))",
            "F9.3 The 3D model is moved and turned by the footprint. It should fit without that.",
        ),
    ],
)
def test_footprints(old, new, expected):
    assert expected in said(check_footprint("Part", changed(SMALL, old, new)))


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "(attr through_hole)",
            "",
            "F7.1 All pads have holes, so its type should be through hole.",
        ),
        (
            '"1" thru_hole rect (at 0 0)',
            '"1" thru_hole rect (at 1 0)',
            "F7.2 Pad 1 is not at the origin, but at 1, 0 mm.?",
        ),
        (
            '"1" thru_hole rect',
            '"1" thru_hole circle',
            "F7.3 Pad 1 should be rectangular, so that people find it.?",
        ),
        (
            '"3" thru_hole circle',
            '"3" thru_hole rect',
            "F7.3 Pad 3 is rectangular. Only the first one should be.?",
        ),
        (
            '(at 0 5.08) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask")',
            '(at 0 5.08) (size 1.7 1.7) (drill 1) (layers "*.Cu" "F.Mask")',
            "F7.4 Pad 3 is not on all copper layers with an opening in the mask on both sides.",
        ),
        (
            '(at 0 5.08) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask")',
            '(at 0 5.08) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask" "F.Paste")',
            "F7.4 Pad 3 has an opening for solder paste, although it has a hole.",
        ),
        (
            "(at 0 5.08) (size 1.7 1.7) (drill 1)",
            "(at 0 5.08) (size 1.7 1.7) (drill 1.5)",
            "F7.5 Pad 3 has less than 0.15 mm of copper around the hole.",
        ),
        (
            "(at 0 5.08) (size 1.7 1.7) (drill 1)",
            "(at 0 5.08) (size 1.7 1.7) (drill 1 (offset 0.3 0))",
            "F7.5 Pad 3 has less than 0.15 mm of copper around the hole.",
        ),
        (
            "(at 0 5.08) (size 1.7 1.7) (drill 1)",
            "(at 0 5.08) (size 1.7 1.7) (drill 0.1)",
            "F7.6 Pad 3 has a hole smaller than 0.2 mm.",
        ),
    ],
)
def test_footprints_with_holes(old, new, expected):
    assert expected in said(check_footprint("Part", changed(HEADER, old, new)))


def test_the_middle_of_a_part():
    text = SMALL
    for old, new in (
        ("(start -0.65 -1.45) (end 0.65 1.45)", "(start 0 -1.45) (end 1.3 1.45)"),
        ("(at 0.94 0)", "(at 1.94 0)"),
    ):
        text = changed(text, old, new)
    middle = "F6.2 The middle of the part is not at the origin, but at 0.65, 0 mm.?"
    assert middle in said(check_footprint("Part", text))


def test_vias_below_a_pad():
    """They need no opening in the mask, but enough copper."""
    via = '(pad "3" thru_hole circle (at 0.94 0) (size 0.5 0.5) (drill 0.2) (layers "*.Cu"))'
    text = changed(SMALL, "(attr smd)", f"(attr smd) {via}")
    assert said(check_footprint("Part", text)) == []


def test_what_is_only_on_the_board():
    """A logo or a test point needs no model, no reference and no value."""
    logo = """(footprint "Logo" (layer "F.Cu") (descr "A logo") (tags "logo")
      (property "Reference" "REF**" (at 0 0 0) (layer "F.SilkS") (hide yes))
      (property "Value" "Logo" (at 0 0 0) (layer "F.Fab") (hide yes))
      (attr board_only exclude_from_pos_files exclude_from_bom)
      (fp_poly (pts (xy 0 0) (xy 1 0) (xy 1 1)) (stroke (width 0)) (fill yes) (layer "F.SilkS")))"""
    assert said(check_footprint("Logo", logo)) == []


def test_a_finding_knows_its_pins_and_its_rule():
    found = check_symbol("Buffer", changed(BUFFER, "(at 7.62 0 180)", "(at -7.62 2.54 0)"))
    stacked = next(one for one in found if one.rule == "S4.3")
    assert stacked.numbers == ("1", "4")
    assert stacked.link == "https://klc.kicad.org/symbol/s4/s4.3/"


def test_long_lists():
    assert listed("ABCDEFG") == "A, B, C, D, E, F and G"
    assert listed("ABCDEFGH") == "A, B, C, D, E, F and 2 more"


@pytest.mark.django_db
def test_rules_that_the_company_does_not_follow(ada, draft_part, settings):
    symbol = changed(BUFFER, '"Reference" "U"', '"Reference" "IC"')
    symbol = changed(symbol, "(offset 0.508)", "(offset 0.254)")
    files = [File("Buffer.kicad_sym", library(symbol))]
    version = world.new_cad(ada, draft_part, files).versions.get()
    assert [one.rule for one in check_convention(version)] == ["S3.6", "S6.1"]
    settings.KLC_EXCEPT = frozenset({"S6.1"})
    assert [one.rule for one in check_convention(version)] == ["S3.6"]
