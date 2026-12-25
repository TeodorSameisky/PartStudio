"""Read a price list that was exported as CSV."""

from dataclasses import dataclass
from decimal import Decimal

from partstudio.core.errors import Invalid
from partstudio.core.tables import Row, read_rows, refuse_rows
from partstudio.domain.pricing.price_text import (
    NotAPrice,
    PriceFormat,
    currency_of,
    for_one,
    read_price,
    read_quantity,
)

COLUMNS = {
    "kpn": ["kpn", "internal part number", "customer part number"],
    "mpn": ["mpn", "manufacturer part number", "mfr part number", "herstellernummer"],
    "manufacturer": ["manufacturer", "mfr", "hersteller"],
    "price": ["price", "unit price", "preis", "einzelpreis", "stückpreis"],
    "quantity": ["quantity", "qty", "from quantity", "moq", "menge", "ab menge"],
    "per": ["per", "price unit", "preiseinheit"],
    "currency": ["currency", "währung"],
}
LARGEST_ROWS = 50_000


@dataclass(frozen=True)
class PriceRow:
    line: int
    kpn: str
    mpn: str
    manufacturer: str
    quantity: int
    price: Decimal  # for one piece


def read_price_list(content: bytes, style: PriceFormat) -> tuple[list[PriceRow], int]:
    """The rows with a price, and the number of rows without one."""
    found = read_rows(
        content,
        COLUMNS,
        is_heading=lambda columns: "price" in columns and bool(columns & {"kpn", "mpn"}),
        delimiters=";,\t",
        no_heading="No heading with a Price column and an MPN or KPN column found.",
    )
    rows: list[PriceRow] = []
    problems, without = [], 0
    for row in found:
        if not (row["kpn"] or row["mpn"]):
            continue
        if not row["price"]:
            without += 1
            continue
        try:
            rows.append(_read(row, style))
        except NotAPrice as error:
            problems.append(f"Row {row.line}: {error}")
        if len(rows) > LARGEST_ROWS:
            raise Invalid(f"A price list can have at most {LARGEST_ROWS} rows.")
    refuse_rows(problems, "The price list has problems.")
    if not rows:
        raise Invalid("The file has no prices.")
    return rows, without


def _read(row: Row, style: PriceFormat) -> PriceRow:
    stated = currency_of(row["currency"])
    if stated and stated != style.currency:
        raise NotAPrice(f"the currency is {stated}, not {style.currency}.")
    price = read_price(row["price"], style)
    quantity = read_quantity(row["quantity"] or "1")
    pieces = read_quantity(row["per"] or str(style.per))
    return PriceRow(
        line=row.line,
        kpn=row["kpn"],
        mpn=row["mpn"],
        manufacturer=row["manufacturer"],
        quantity=quantity,
        price=for_one(price, pieces),
    )
