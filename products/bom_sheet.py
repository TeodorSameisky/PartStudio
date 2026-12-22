"""The enhanced BOM as an Excel file, for example for the EMS.

Each BOM line is one row and its MPNs stand side by side, so no quantity appears twice.
"""

import io
import re

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from products.avl import with_approved_mpns
from sources.models import Status

COLUMNS = [
    ("Line", 6),
    ("KPN", 14),
    ("Description", 38),
    ("Quantity", 10),
    ("References", 34),
    ("Note", 30),
]
HEADING_ROW = 5


def bom_sheet(revision):
    """The name and content of the file."""
    now = timezone.localtime()
    lines = with_approved_mpns(revision.lines.all())
    most = max([1, *(len(line.uses) for line in lines)])
    columns = COLUMNS + [
        column
        for number in range(1, most + 1)
        for column in ((f"Manufacturer {number}", 20), (f"MPN {number}", 26))
    ]
    book = Workbook()
    sheet = book.active
    sheet.title = "BOM"
    _write(sheet, 1, [str(revision)], bold=True)
    released = (
        f"Released {timezone.localtime(revision.released_at):%Y-%m-%d}"
        if (revision.is_released)
        else "DRAFT, NOT RELEASED"
    )
    _write(sheet, 2, [released], bold=not revision.is_released)
    _write(sheet, 3, [f"Approved MPNs as of {now:%Y-%m-%d %H:%M}. Notes may limit their use."])
    _write(sheet, HEADING_ROW, [name for name, _ in columns], bold=True)
    for number, line in enumerate(lines, 1):
        row = [number, line.kpn, line.text, float(line.quantity), line.designators, _note(line)]
        for use in line.uses:
            row += [use.manufacturer_part.manufacturer.name, use.manufacturer_part.mpn]
        _write(sheet, HEADING_ROW + number, row, wrap=True)
    for number, (_, width) in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(number)].width = width
    sheet.freeze_panes = f"C{HEADING_ROW + 1}"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.print_title_rows = f"{HEADING_ROW}:{HEADING_ROW}"
    content = io.BytesIO()
    book.save(content)
    name = re.sub(r"[^\w.-]+", " ", f"{revision.pcb} {revision.name} BOM {now:%Y-%m-%d}").strip()
    return f"{name}.xlsx", content.getvalue()


def _note(line):
    notes = [line.problem] if line.problem else []
    if line.part and line.part.do_not_use:
        notes = [line.part.warning]
    for use in line.uses:
        item = use.manufacturer_part
        if item.status == Status.OBSOLETE and not line.problem:
            notes.append(f"{item.mpn}: obsolete")
        if use.restriction:
            notes.append(f"{item.mpn}: {use.restriction}")
    return "\n".join(notes)


def _write(sheet, row, values, *, bold=False, wrap=False):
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
