"""Read prices that were typed in or sent as a CSV price list. Nothing is guessed."""

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal

from products.bom_file import SHOWN_PROBLEMS, BomProblems, clean_heading, read_text

COLUMNS = {
    "kpn": ["kpn", "internal part number", "customer part number"],
    "mpn": ["mpn", "manufacturer part number", "mfr part number", "herstellernummer"],
    "manufacturer": ["manufacturer", "mfr", "hersteller"],
    "price": ["price", "unit price", "preis", "einzelpreis", "stückpreis"],
    "quantity": ["quantity", "qty", "from quantity", "moq", "menge", "ab menge"],
    "per": ["per", "price unit", "preiseinheit"],
    "currency": ["currency", "währung"],
}
SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}
LARGEST_ROWS = 50_000


class NotAPrice(ValueError):
    pass


@dataclass
class PriceRow:
    line: int
    kpn: str
    mpn: str
    manufacturer: str
    quantity: int
    price: Decimal


def read_price(text, currency, comma=False):
    """A price above zero. `comma` says that the comma is the decimal separator."""
    found = re.fullmatch(r"([€$£]|[A-Z]{3})?\s*([0-9.,]+)\s*([€$£]|[A-Z]{3})?", text.strip())
    if not found:
        raise NotAPrice(f"“{text}” is not a price.")
    for sign in (found[1], found[3]):
        if sign and SYMBOLS.get(sign, sign) != currency:
            raise NotAPrice(f"“{text}” is not in {currency}.")
    decimal, thousands = (",", ".") if comma else (".", ",")
    number = found[2]
    group, point = re.escape(thousands), re.escape(decimal)
    # 1,234 alone could be one or a thousand, so thousands need decimals behind them.
    plain, grouped = rf"[0-9]+({point}[0-9]{{1,8}})?", rf"[1-9][0-9]{{0,2}}({group}[0-9]{{3}})+"
    if re.fullmatch(grouped, number):
        raise NotAPrice(f"“{text}” is unclear. Check the decimal separator.")
    if not re.fullmatch(rf"{plain}|{grouped}{point}[0-9]{{1,8}}", number):
        raise NotAPrice(f"“{text}” is not a price.")
    value = Decimal(number.replace(thousands, "").replace(decimal, "."))
    if not 0 < value < 10**9:
        raise NotAPrice(f"“{text}” is not a price.")
    return value


def read_quantity(text):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", text.strip()):
        raise NotAPrice(f"“{text}” is not a whole quantity.")
    return int(text)


def per_piece(price, per):
    value = (price / per).quantize(Decimal("1e-8"))
    if not value:
        raise NotAPrice("The price for one piece is too small.")
    return value


def read_breaks(text, currency, per=1):
    """Typed prices, one per line: a quantity, a colon and a price."""
    breaks = {}
    for line in filter(None, map(str.strip, text.splitlines())):
        quantity, colon, price = line.partition(":")
        if not colon:
            quantity, price = "1", line
        # Typed prices have no thousands separators, so both separators are clear.
        value = read_price(price, currency, comma="," in price and "." not in price)
        number = read_quantity(quantity)
        if number in breaks:
            raise NotAPrice(f"The quantity {number} is there twice.")
        breaks[number] = per_piece(value, per)
    if not breaks:
        raise NotAPrice("Enter at least one price.")
    return breaks


def read_price_list(content, currency, *, comma=False, per=1):
    """The rows with a price, and the number of rows without one."""
    try:
        return _read(read_text(content), currency, comma, per)
    except csv.Error as error:
        raise BomProblems([f"This is not a readable CSV file: {error}."]) from error


def _table(text):
    for delimiter in (";", ",", "\t"):
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        for tried, cells in enumerate(reader):
            names = [clean_heading(cell) for cell in cells]
            columns = {
                column: names.index(spelling)
                for column, spellings in COLUMNS.items()
                for spelling in reversed(spellings)
                if spelling in names
            }
            if "price" in columns and columns.keys() & {"kpn", "mpn"}:
                return columns, ((reader.line_num, row) for row in reader)
            if tried > 30:
                break
    raise BomProblems(["No heading with a Price column and an MPN or KPN column found."])


def _read(text, currency, comma, per):
    columns, table = _table(text)
    rows, problems, without = [], [], 0
    for line, cells in table:

        def cell(column, cells=cells):
            index = columns.get(column)
            return cells[index].strip() if index is not None and index < len(cells) else ""

        if not (cell("kpn") or cell("mpn")):
            continue
        if not cell("price"):
            without += 1
            continue
        try:
            stated = cell("currency").upper()
            if stated and SYMBOLS.get(stated, stated) != currency:
                raise NotAPrice(f"the currency is {stated}, not {currency}.")
            price = read_price(cell("price"), currency, comma)
            quantity = read_quantity(cell("quantity") or "1")
            pieces = read_quantity(cell("per") or str(per))
            price = per_piece(price, pieces)
        except NotAPrice as error:
            problems.append(f"Row {line}: {error}")
            continue
        rows.append(PriceRow(line, cell("kpn"), cell("mpn"), cell("manufacturer"), quantity, price))
        if len(rows) > LARGEST_ROWS:
            raise BomProblems([f"A price list can have at most {LARGEST_ROWS} rows."])
    if problems:
        more = len(problems) - SHOWN_PROBLEMS
        extra = [f"{more} more rows have problems."] if more > 0 else []
        raise BomProblems(problems[:SHOWN_PROBLEMS] + extra)
    if not rows:
        raise BomProblems(["The file has no prices."])
    return rows, without
