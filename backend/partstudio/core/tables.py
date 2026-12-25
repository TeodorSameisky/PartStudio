"""Read tables that other programs export as CSV. Nothing is guessed: unclear files are refused."""

import csv
import io
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass

from partstudio.core.errors import Invalid

SHOWN_PROBLEMS = 20
TITLE_ROWS = 30  # so many rows may stand above the heading


@dataclass(frozen=True)
class Row:
    """One row below the heading. `line` is its number in the file, as an editor shows it."""

    line: int
    columns: Mapping[str, int]
    cells: Sequence[str]

    def __getitem__(self, column: str) -> str:
        """The trimmed text of a column, empty if the file does not have it."""
        index = self.columns.get(column)
        return self.cells[index].strip() if index is not None and index < len(self.cells) else ""


def decode(content: bytes) -> str:
    """UTF-8, UTF-16 with a mark, or the encoding of western Windows."""
    utf16 = content.startswith((b"\xff\xfe", b"\xfe\xff"))
    for encoding in ["utf-16"] if utf16 else ["utf-8-sig", "cp1252"]:
        try:
            text = content.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" not in text:
            return text
    raise Invalid("This is not a CSV file. Export it as CSV.")


def _heading(cell: str) -> str:
    return re.sub(r"[\s_]+", " ", cell).strip().casefold()


def read_rows(
    content: bytes,
    spellings: Mapping[str, Sequence[str]],
    *,
    is_heading: Callable[[set[str]], bool],
    delimiters: str,
    no_heading: str,
) -> Iterator[Row]:
    """The rows below the heading, which may follow a title.

    `spellings` names each column's possible headings, the preferred one first. The first
    delimiter with a row that `is_heading` accepts is used.
    """
    text = decode(content)
    try:
        for delimiter in delimiters:
            reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
            for tried, cells in enumerate(reader):
                names = [_heading(cell) for cell in cells]
                columns = {
                    column: names.index(spelling)
                    for column, known in spellings.items()
                    for spelling in reversed(known)
                    if spelling in names
                }
                if is_heading(set(columns)):
                    for row in reader:
                        yield Row(reader.line_num, columns, row)
                    return
                if tried > TITLE_ROWS:
                    break
    except csv.Error as error:
        raise Invalid(f"This is not a readable CSV file: {error}.") from error
    raise Invalid(no_heading)


def refuse_rows(problems: Sequence[str], message: str) -> None:
    """Raise the problems of single rows, if there are any. The first ones are enough."""
    if not problems:
        return
    more = len(problems) - SHOWN_PROBLEMS
    extra = [f"{more} more rows have problems."] if more > 0 else []
    raise Invalid(message, rows=[*problems[:SHOWN_PROBLEMS], *extra])
