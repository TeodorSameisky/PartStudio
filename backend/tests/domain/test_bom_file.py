from decimal import Decimal

import pytest

from partstudio.core.errors import Invalid
from partstudio.domain.products.bom_file import read_bom

BOM = "Reference,Qty,KPN,Value\n"


def rows(content):
    result = read_bom(content if isinstance(content, bytes) else content.encode())
    return [(row.kpn, row.quantity, row.designators, row.description) for row in result.rows]


def test_a_kicad_export_is_read():
    text = (
        '"Reference","Value","Qty","DNP","KPN"\n'
        '"R1,R2","10k","2","","1102-001"\n'
        '"C1","100n","1","DNP","1201-001"\n'
        '"H1","Hole","1","","~"\n'
        '"R7","10k","1","","1102-001"\n'
    )
    assert rows(text) == [
        ("1102-001", 3, ["R1", "R2", "R7"], "10k"),
        ("", 1, ["H1"], "Hole"),
    ]
    assert read_bom(text.encode()).not_fitted == 1


@pytest.mark.parametrize(
    "content",
    [
        "KPN;Menge\n1102-001;2\n",
        "\ufeffkpn,quantity\r\n1102-001,2\r\n",
        "Drive X\n\nKPN\tRef Des\n1102-001\tR1 R2\n",
        "KPN;Menge\n1102-001;2\n".encode("utf-16"),
        "Designation;KPN;Quantity\nWiderstand für X;1102-001;2\n".encode("cp1252"),
    ],
)
def test_other_layouts_are_read(content):
    assert [row[:2] for row in rows(content)] == [("1102-001", 2)]


def test_amounts_can_be_fractions():
    assert rows("KPN;Menge\n9001-001;0,5\n")[0][1] == Decimal("0.5")


def test_problems_are_listed_by_row():
    text = BOM + "R1,many,1102-001,\nR2 R3,3,1102-002,\nR4,1,1102-003,\nR4,1,1102-004,\n"
    with pytest.raises(Invalid) as error:
        read_bom(text.encode())
    problems = error.value.rows
    assert [problem.split(":")[0] for problem in problems] == ["Row 2", "Row 3", "Row 5"]
    assert "R4 is already in row 4" in problems[2]


@pytest.mark.parametrize(
    "content",
    [
        *(b"", b"PK\x03\x04\x00\x00", b"MPN,Qty\nX,1\n", b"KPN,Qty\n", b"KPN,Qty\n1,0\n"),
        *(b"KPN,Qty\n1,\n", b'KPN,Qty\n1,"1,000"\n', b"\xff\xfe\x00"),
    ],
)
def test_unusable_files_are_refused(content):
    with pytest.raises(Invalid):
        read_bom(content)


def test_ranges_do_not_have_to_match_the_quantity():
    assert rows(BOM + "R1-R4,4,1102-001,\n")[0][1] == 4
