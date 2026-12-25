import uuid
from decimal import Decimal

import pytest

from partstudio.core.errors import Invalid, Missing, NeedsConfirmation, Outdated, need_reason
from partstudio.core.models import get, lock
from partstudio.core.tables import decode, read_rows, refuse_rows
from partstudio.core.text import in_natural_order, match_key, one_line, plain, split_references
from partstudio.platform.identity.models import Role


def test_text_helpers():
    assert match_key("CRCW-0603 10K0") == match_key("crcw060310k0")
    assert match_key("Würth & Co.") == "würthco"
    assert one_line("  a \n b ") == "a b"
    assert in_natural_order(["R10", "R2", "C1"]) == ["C1", "R2", "R10"]
    assert split_references("R1, R2;R3\nR4") == ["R1", "R2", "R3", "R4"]


@pytest.mark.parametrize(
    ("number", "text"),
    [("10", "10"), ("0.500", "0.5"), ("1E-8", "0.00000001"), ("1E+3", "1000"), ("5.0", "5")],
)
def test_numbers_are_written_plainly(number, text):
    assert plain(Decimal(number)) == text


def test_what_an_invalid_input_says():
    error = Invalid(fields={"name": "Enter a name.", "code": ["Short.", "Odd."]})
    assert str(error) == "Enter a name." and error.fields["code"] == ["Short.", "Odd."]
    assert str(Invalid(rows=["Row 2"])) == "Row 2" and str(Invalid()) == "This is not valid."
    assert need_reason("  Typo ") == "Typo"
    with pytest.raises(Invalid) as caught:
        need_reason(" ")
    assert list(caught.value.fields) == ["reason"]
    doubts = NeedsConfirmation(["A.", "B."], {"known": [1]})
    assert (str(doubts), doubts.details) == ("A. B.", {"known": [1]})


@pytest.mark.django_db
def test_records_are_found_or_missing():
    role = Role.objects.first()
    assert get(Role, pk=role.pk) == role and lock(role) == role
    with pytest.raises(Missing, match="This role does not exist"):
        get(Role, pk=uuid.uuid4())
    with pytest.raises(Missing, match="no longer exists"):
        lock(Role(pk=uuid.uuid4()))
    with pytest.raises(Outdated):
        lock(role, version=5)


def rows(text, **options):
    spellings = {"number": ["number", "no"], "name": ["name"]}
    settings = {
        "is_heading": lambda columns: "number" in columns,
        "delimiters": ";,",
        "no_heading": "No heading.",
        **options,
    }
    content = text.encode() if isinstance(text, str) else text
    return [
        (row.line, row["number"], row["name"]) for row in read_rows(content, spellings, **settings)
    ]


def test_tables_are_read_below_their_heading():
    text = 'A title\n\nNo;Name\n1;"One\nline"\n2\n'
    assert rows(text) == [(5, "1", "One\nline"), (6, "2", "")]
    assert rows("NUMBER,name\n1,x\n") == [(2, "1", "x")]
    assert rows("Number_;Name\n1;x\n".replace("_", "")) == [(2, "1", "x")]
    with pytest.raises(Invalid, match="No heading"):
        rows("1;2\n")


def test_encodings():
    assert decode("Größe".encode()) == decode("Größe".encode("cp1252")) == "Größe"
    assert decode("Größe".encode("utf-16")) == decode("\ufeffGröße".encode()) == "Größe"
    for binary in (b"PK\x03\x04\x00\x00", b"\xff\xfe\x00"):
        with pytest.raises(Invalid, match="CSV"):
            decode(binary)


def test_only_the_first_problems_of_a_file_are_shown():
    refuse_rows([], "Problems.")
    with pytest.raises(Invalid) as error:
        refuse_rows([f"Row {n}" for n in range(30)], "Problems.")
    assert len(error.value.rows) == 21 and error.value.rows[-1] == "10 more rows have problems."
