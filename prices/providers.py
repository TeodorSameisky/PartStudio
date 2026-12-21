"""Connections to distributors.

A connection is a function that takes a ManufacturerPart and returns a list of offers:

    {"sku": str, "url": str, "stock": int or None, "currency": "EUR",
     "breaks": [[quantity, "unit price"], ...]}

It raises PriceError with a readable message when the provider cannot answer.
"""


class PriceError(Exception):
    pass


# Provider code -> function. No distributor is connected yet.
CONNECTIONS = {}
