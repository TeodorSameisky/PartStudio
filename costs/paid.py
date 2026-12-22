"""Compare what was paid for assembled boards with the calculated parts cost."""

from decimal import Decimal

from costs.calculate import money
from costs.rates import exchange_rates


def compare_purchases(revision, cost):
    rates = exchange_rates()
    rows = []
    for purchase in revision.purchases.filter(removed_at=None):
        parts, missing = cost.parts_for_one(purchase.quantity)
        difference = None
        if purchase.currency in rates and not missing:
            difference = purchase.price / rates[purchase.currency] - parts
        rows.append(
            {
                "purchase": purchase,
                "shown_price": money(purchase.price, 4),
                "shown_parts": money(parts, 4),
                "missing": missing,
                "shown_difference": "" if difference is None else money(difference),
            }
        )
    return rows


def last_purchases(revisions):
    """The newest purchase of every board in a product, and their sum if all are known."""
    rates = exchange_rates()
    rows, total = [], Decimal(0)
    for revision, number in revisions:
        purchase = revision.purchases.filter(removed_at=None).first()
        row = {"revision": revision, "number": number, "purchase": purchase, "shown_total": ""}
        if purchase:
            row["shown_price"] = money(purchase.price, 4)
        if purchase and purchase.currency in rates:
            amount = purchase.price / rates[purchase.currency] * number
            row["shown_total"] = money(amount)
            total = None if total is None else total + amount
        else:
            total = None
        rows.append(row)
    return rows, money(total) if rows and total is not None else ""
