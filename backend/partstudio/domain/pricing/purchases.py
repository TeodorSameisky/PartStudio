"""What was really paid for assembled boards, and how that compares with the calculation."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from partstudio.core.errors import Conflict, need_reason
from partstudio.core.models import lock
from partstudio.domain.pricing.cost import Cost
from partstudio.domain.pricing.models import Purchase
from partstudio.domain.pricing.rates import exchange_rates
from partstudio.domain.products.models import PcbRevision
from partstudio.domain.products.usage import Board
from partstudio.platform.audit.log import record
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


@dataclass(frozen=True)
class PurchaseDetails:
    """What people enter about a purchase."""

    supplier: str
    quantity: int
    price: Decimal
    currency: str
    reference: str = ""
    ordered_on: date = field(default_factory=timezone.localdate)


def _state(purchase: Purchase) -> dict[str, Any]:
    """For the audit log, without the price."""
    return {
        "ems": purchase.supplier,
        "order_number": purchase.reference,
        "date": str(purchase.ordered_on),
        "boards": purchase.quantity,
    }


@transaction.atomic
def add_purchase(actor: User, revision: PcbRevision, details: PurchaseDetails) -> Purchase:
    require(actor, Privilege.COST_EDIT)
    if not revision.is_approved:
        raise Conflict("Release the revision first, so it is clear what was bought.")
    purchase = Purchase(
        revision=revision,
        created_by=actor,
        supplier=details.supplier.strip(),
        reference=details.reference.strip(),
        ordered_on=details.ordered_on,
        quantity=details.quantity,
        price=details.price,
        currency=details.currency,
    ).save_checked()
    record(actor, "purchase.added", purchase, after=_state(purchase))
    return purchase


@transaction.atomic
def remove_purchase(actor: User, purchase: Purchase, *, reason: str) -> Purchase:
    require(actor, Privilege.COST_EDIT)
    reason = need_reason(reason, "Say why you remove it.")
    purchase = lock(purchase)
    if purchase.removed_at is None:
        purchase.removed_at = timezone.now()
        purchase.save(update_fields=["removed_at"])
        record(actor, "purchase.removed", purchase, before=_state(purchase), reason=reason)
    return purchase


@dataclass(frozen=True)
class PaidComparison:
    """A purchase beside the calculated parts cost for the same number of boards."""

    purchase: Purchase
    parts: Decimal  # the calculated parts of one board
    missing: int  # lines without a price
    difference: Decimal | None  # what assembly and everything else cost, if all is known


def compare_purchases(user: User, revision: PcbRevision, cost: Cost) -> list[PaidComparison]:
    require(user, Privilege.COST_VIEW)
    rates, rows = exchange_rates(cost.currency), []
    for purchase in revision.purchases.filter(removed_at=None).select_related("created_by"):
        parts = cost.total_for(purchase.quantity)
        difference = None
        if purchase.currency in rates and not parts.missing:
            difference = purchase.price / rates[purchase.currency] - parts.each
        rows.append(PaidComparison(purchase, parts.each, parts.missing, difference))
    return rows


@dataclass(frozen=True)
class PaidBoard:
    """The newest purchase of a board that goes into a product."""

    board: Board
    purchase: Purchase | None
    total: Decimal | None  # for one product, in the company's currency


def last_purchases(user: User, boards: Iterable[Board], cost: Cost) -> list[PaidBoard]:
    """What the boards of a product cost last time, in the currency of its other costs."""
    require(user, Privilege.COST_VIEW)
    rates, rows = exchange_rates(cost.currency), []
    for board in boards:
        purchase = board.revision.purchases.filter(removed_at=None).first()
        total = None
        if purchase and purchase.currency in rates:
            total = purchase.price / rates[purchase.currency] * board.quantity
        rows.append(PaidBoard(board, purchase, total))
    return rows


def newest_purchases(user: User, revisions: Iterable[PcbRevision]) -> list[Purchase]:
    """The newest purchase of each of these PCBs, of whatever revision was bought last."""
    require(user, Privilege.COST_VIEW)
    pcbs = {revision.pcb_id for revision in revisions}
    found = Purchase.objects.filter(removed_at=None, revision__pcb__in=pcbs)
    newest: dict[object, Purchase] = {}
    for purchase in found.select_related("revision__pcb"):
        newest.setdefault(purchase.revision.pcb_id, purchase)
    return list(newest.values())
