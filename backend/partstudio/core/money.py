"""The currencies that prices can have."""

from decimal import Decimal

CURRENCIES = ("EUR", "USD", "GBP", "CHF", "CNY", "JPY")

SMALLEST_PRICE = Decimal("0.00000001")  # what the database stores
