"""Read a BOM exported as CSV. Problems are listed by row, never guessed."""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from partstudio.core.errors import Invalid
from partstudio.core.tables import Row, read_rows, refuse_rows
from partstudio.core.text import split_references
from partstudio.domain.products.models import BomLine

COLUMNS = {
    "kpn": ["kpn", "internal part number", "part number", "item number"],
    "quantity": ["quantity", "qty", "qnty", "menge", "anzahl"],
    "designators": [
        "designators", "designator", "references", "reference", "refdes", "ref des", "refs",
        "ref", "reference designators", "reference designator",
    ],
    "description": ["description", "value", "comment", "designation"],
    "not_fitted": ["dnp", "dni", "do not populate", "not fitted"],
}  # fmt: skip
LARGEST_ROWS = 20_000


@dataclass
class BomRow:
    """Everything needed of one part number. Rows without one stay apart."""

    kpn: str
    quantity: Decimal
    designators: list[str]
    description: str


@dataclass
class BomFile:
    rows: list[BomRow] = field(default_factory=list)
    not_fitted: int = 0

    @property
    def lines(self) -> list[BomLine]:
        """For a revision that the caller names, or to look them up without one."""
        return [
            BomLine(
                kpn=row.kpn,
                quantity=row.quantity,
                designators=", ".join(row.designators),
                description=row.description,
            )
            for row in self.rows
        ]


class _Problem(ValueError):
    """Why a row cannot be read."""


def read_bom(content: bytes) -> BomFile:
    """The rows of the file, added up by part number."""
    found = read_rows(
        content,
        COLUMNS,
        is_heading=lambda columns: "kpn" in columns and bool(columns & {"quantity", "designators"}),
        delimiters=",;\t",
        no_heading="No heading with a KPN column and a quantity or reference column found.",
    )
    bom, by_kpn = BomFile(), dict[str, BomRow]()
    problems: list[str] = []
    seen: dict[str, int] = {}  # reference to its row
    for row in found:
        kpn, designators = _cell(row, "kpn"), split_references(_cell(row, "designators"))
        if not (kpn or designators or _cell(row, "quantity")):
            continue
        if _cell(row, "not_fitted").casefold() not in ("", "0", "no", "false"):
            bom.not_fitted += 1
            continue
        try:
            if len(kpn) > 60:
                raise _Problem("the part number is too long.")
            quantity = _amount(_cell(row, "quantity"), designators)
        except _Problem as problem:
            problems.append(f"Row {row.line}: {problem}")
            continue
        for item in designators:
            if item != "-" and seen.setdefault(item, row.line) != row.line:
                problems.append(f"Row {row.line}: {item} is already in row {seen[item]}.")
        if kpn and kpn in by_kpn:
            by_kpn[kpn].quantity += quantity
            by_kpn[kpn].designators += designators
            continue
        entry = BomRow(kpn, quantity, designators, _cell(row, "description")[:300])
        bom.rows.append(entry)
        if kpn:
            by_kpn[kpn] = entry
        if len(bom.rows) > LARGEST_ROWS:
            raise Invalid(f"A BOM can have at most {LARGEST_ROWS} rows.")
    refuse_rows(problems, "The BOM has problems.")
    if not bom.rows:
        raise Invalid("The file has a heading but no parts.")
    return bom


def _cell(row: Row, column: str) -> str:
    value = row[column]
    return "" if value == "~" else value  # KiCad writes this for an empty field


def _amount(text: str, designators: list[str]) -> Decimal:
    """The quantity, which must fit the references if both are there."""
    if designators and not text:
        return Decimal(len(designators))
    amount = _quantity(text)
    is_range = re.compile(r"\d\s*(-|\.\.)\s*[A-Za-z]*\d|^-$")  # R1-R4 cannot be counted
    can_count = designators and not any(is_range.search(item) for item in designators)
    if can_count and amount != len(designators):
        raise _Problem(f"the quantity is {text}, but {len(designators)} references are listed.")
    return amount


def _quantity(text: str) -> Decimal:
    # 1,000 could be one or a thousand.
    unclear = re.fullmatch(r"[1-9][0-9]*,[0-9]{3}", text)
    if unclear or not re.fullmatch(r"[0-9]{1,8}([.,][0-9]{1,4})?", text):
        raise _Problem(f"“{text}” is not a quantity.")
    value = Decimal(text.replace(",", "."))
    if not value:
        raise _Problem(f"“{text}” is not a quantity.")
    return value
