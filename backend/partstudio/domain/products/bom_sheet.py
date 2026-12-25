"""The BOM with approved MPNs as an Excel file, for example for the EMS.

Each BOM line is one row and its MPNs stand side by side, so no quantity appears twice.
"""

import io
import re
from collections.abc import Sequence

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from partstudio.domain.manufacturers.models import MpnStatus
from partstudio.domain.products.bom import KnownLine, LineProblem, known_lines
from partstudio.domain.products.models import PcbRevision

COLUMNS = [
    ("Line", 6),
    ("KPN", 14),
    ("Description", 38),
    ("Quantity", 10),
    ("References", 34),
    ("Note", 30),
]
HEADING_ROW = 5


def bom_sheet(revision: PcbRevision) -> tuple[str, bytes]:
    """The name and content of the file."""
    now = timezone.localtime()
    lines = known_lines(revision)
    most = max([1, *(len(line.uses) for line in lines)])
    columns = COLUMNS + [
        column
        for number in range(1, most + 1)
        for column in ((f"Manufacturer {number}", 20), (f"MPN {number}", 26))
    ]
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.title = "BOM"
    _write(sheet, 1, [str(revision)], bold=True)
    released = "DRAFT, NOT RELEASED"
    if revision.is_approved and revision.decided_at:
        released = f"Released {timezone.localtime(revision.decided_at):%Y-%m-%d}"
    _write(sheet, 2, [released], bold=not revision.is_approved)
    _write(sheet, 3, [f"Approved MPNs as of {now:%Y-%m-%d %H:%M}. Notes may limit their use."])
    _write(sheet, HEADING_ROW, [name for name, _ in columns], bold=True)
    for number, line in enumerate(lines, 1):
        row: list[str | float] = [number, line.kpn, line.description, float(line.quantity)]
        row += [line.designators, _note(line)]
        for use in line.uses:
            row += [use.manufacturer_part.manufacturer.name, use.manufacturer_part.mpn]
        _write(sheet, HEADING_ROW + number, row, wrap=True)
    for number, (_, width) in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(number)].width = width
    sheet.freeze_panes = f"C{HEADING_ROW + 1}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    if sheet.sheet_properties.pageSetUpPr:
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = f"{HEADING_ROW}:{HEADING_ROW}"
    content = io.BytesIO()
    book.save(content)
    name = re.sub(r"[^\w.-]+", " ", f"{revision.pcb} {revision.name} BOM {now:%Y-%m-%d}").strip()
    return f"{name}.xlsx", content.getvalue()


def _note(line: KnownLine) -> str:
    notes = []
    if line.part and line.part.do_not_use:
        notes.append(line.part.warning)
    elif line.problem:
        notes.append(line.problem.label)
    for use in line.uses:
        item = use.manufacturer_part
        if item.status == MpnStatus.OBSOLETE and line.problem != LineProblem.OBSOLETE:
            notes.append(f"{item.mpn}: obsolete")
        if use.restriction:
            notes.append(f"{item.mpn}: {use.restriction}")
    return "\n".join(notes)


def _write(
    sheet: Worksheet,
    row: int,
    values: Sequence[str | float],
    *,
    bold: bool = False,
    wrap: bool = False,
) -> None:
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column)
        if isinstance(value, str):
            # Always as text: "=..." must not become a formula.
            cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell.data_type = "s"
        else:
            cell.value = value
        cell.font = Font(bold=bold)
        cell.alignment = Alignment(vertical="top", wrap_text=wrap)
