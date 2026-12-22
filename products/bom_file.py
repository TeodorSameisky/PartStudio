"""Read a BOM exported as CSV. Problems are listed by row, never guessed."""

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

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
SHOWN_PROBLEMS = 20


class BomProblems(ValueError):
    def __init__(self, problems):
        super().__init__("The BOM could not be read.")
        self.problems = problems


@dataclass
class Row:
    kpn: str
    quantity: Decimal
    designators: list = field(default_factory=list)
    description: str = ""


@dataclass
class Result:
    rows: list
    not_fitted: int = 0


def read_text(content):
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16"]
    else:
        encodings = ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" not in text:
            return text
    raise BomProblems(["This is not a CSV file. Export it as CSV."])


def clean_heading(cell):
    return re.sub(r"[\s_]+", " ", cell).strip().casefold()


def _find_columns(cells):
    names = [clean_heading(cell) for cell in cells]
    found = {}
    for column, spellings in COLUMNS.items():
        for spelling in spellings:
            if spelling in names:
                found[column] = names.index(spelling)
                break
    return found


def _table(text):
    """The columns and the numbered rows below the heading, which may follow a title."""
    for delimiter in (",", ";", "\t"):
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        for tried, cells in enumerate(reader):
            columns = _find_columns(cells)
            if "kpn" in columns and columns.keys() & {"quantity", "designators"}:
                return columns, ((reader.line_num, row) for row in reader)
            if tried > 30:
                break
    raise BomProblems(["No heading with a KPN column and a quantity or reference column found."])


def _quantity(text):
    if not re.fullmatch(r"[0-9]{1,8}([.,][0-9]{1,4})?", text):
        raise InvalidOperation
    if re.fullmatch(r"[1-9][0-9]*,[0-9]{3}", text):
        raise InvalidOperation  # 1,000 could be one or a thousand
    value = Decimal(text.replace(",", "."))
    if not value:
        raise InvalidOperation
    return value


def read_bom(content):
    try:
        return _read(read_text(content))
    except csv.Error as error:
        raise BomProblems([f"This is not a readable CSV file: {error}."]) from error


def _read(text):
    columns, table = _table(text)
    rows, by_kpn, seen, problems, not_fitted = [], {}, {}, [], 0
    for line, cells in table:

        def cell(column, cells=cells):
            index = columns.get(column)
            value = cells[index].strip() if index is not None and index < len(cells) else ""
            return "" if value == "~" else value

        kpn, quantity = cell("kpn"), cell("quantity")
        designators = [item for item in re.split(r"[\s,;]+", cell("designators")) if item]
        if not (kpn or quantity or designators):
            continue
        if cell("not_fitted").casefold() not in ("", "0", "no", "false"):
            not_fitted += 1
            continue
        if len(kpn) > 60:
            problems.append(f"Row {line}: the part number is too long.")
            continue
        if quantity or not designators:
            try:
                amount = _quantity(quantity)
            except InvalidOperation:
                problems.append(f"Row {line}: “{quantity}” is not a quantity.")
                continue
        else:
            amount = Decimal(len(designators))
        ranges = any(re.search(r"\d\s*(-|\.\.)\s*[A-Za-z]*\d|^-$", item) for item in designators)
        if designators and not ranges and amount != len(designators):
            problems.append(
                f"Row {line}: the quantity is {quantity}, but {len(designators)} references "
                "are listed."
            )
            continue
        for item in designators:
            if item != "-" and seen.setdefault(item, line) != line:
                problems.append(f"Row {line}: {item} is already in row {seen[item]}.")
        if kpn and kpn in by_kpn:
            by_kpn[kpn].quantity += amount
            by_kpn[kpn].designators += designators
            continue
        row = Row(kpn, amount, designators, cell("description")[:300])
        rows.append(row)
        if kpn:
            by_kpn[kpn] = row
        if len(rows) > LARGEST_ROWS:
            raise BomProblems([f"A BOM can have at most {LARGEST_ROWS} rows."])
    if problems:
        more = len(problems) - SHOWN_PROBLEMS
        extra = [f"{more} more rows have problems."] if more > 0 else []
        raise BomProblems(problems[:SHOWN_PROBLEMS] + extra)
    if not rows:
        raise BomProblems(["The file has a heading but no parts."])
    return Result(rows, not_fitted)
