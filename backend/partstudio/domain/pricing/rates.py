"""The company's currency, and what it buys in the others.

The European Central Bank publishes what one euro buys. Exactly that is stored, so the company can
choose another currency at any time. The rates come from the Frankfurter API, and only currency
codes are sent. If it cannot be reached, the last known rates stay in use.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from partstudio.core.errors import Unavailable
from partstudio.core.models import lock
from partstudio.core.money import CURRENCIES
from partstudio.domain.pricing.models import CostSettings, ExchangeRate
from partstudio.platform.audit.log import record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

EURO = "EUR"  # the bank's own currency
OLD = timedelta(days=7)  # the bank publishes on every working day


# --- The company's currency ------------------------------------------------


def company_currency() -> str:
    """All costs are calculated in it. COST_CURRENCY counts until somebody chooses one."""
    chosen = CostSettings.objects.first()
    return chosen.currency if chosen else settings.COST_CURRENCY


@transaction.atomic
def choose_currency(actor: User, currency: str) -> None:
    """For all costs from now on. Offers and purchases keep the currency they were made in."""
    require(actor, Privilege.PRICE_MANAGE)
    start = {"currency": settings.COST_CURRENCY}
    chosen = lock(CostSettings.objects.get_or_create(defaults=start)[0])
    before, chosen.currency = chosen.currency, currency
    chosen.full_clean()
    chosen.save()
    record_change(
        actor, "cost_settings.changed", chosen, {"currency": before}, {"currency": currency}
    )


# --- What it buys ----------------------------------------------------------


@dataclass(frozen=True)
class Rate:
    """How much one unit of the company's currency buys. Two published rates can be behind it."""

    rate: Decimal
    published_on: date  # the older one

    @property
    def old(self) -> bool:
        return self.published_on < timezone.localdate() - OLD


def foreign_rates(company: str) -> dict[str, Rate]:
    """What the company's currency buys in every other one with a known rate."""
    known = ExchangeRate.objects.in_bulk()
    euro = {EURO: Decimal(1)} | {code: one.rate for code, one in known.items()}
    if company not in euro:
        return {}
    return {
        code: Rate(
            euro[code] / euro[company],
            min(known[one].published_on for one in (code, company) if one != EURO),
        )
        for code in CURRENCIES
        if code in euro and code != company
    }


def exchange_rates(company: str) -> dict[str, Decimal]:
    """The same as plain numbers. Dividing a price by them gives it in the company's currency."""
    foreign = {code: one.rate for code, one in foreign_rates(company).items()}
    return {company: Decimal(1)} | foreign


# --- Asking for the rates --------------------------------------------------


def refresh(actor: User) -> None:
    """Ask now instead of waiting for the job."""
    require(actor, Privilege.PRICE_MANAGE)
    update_rates()


def update_rates() -> int:
    """Store the newest rates. Returns how many there are."""
    if not settings.EXCHANGE_RATES_URL:
        raise Unavailable("Exchange rates are turned off in the settings of this server.")
    found = _fetch()
    for code, (rate, day) in found.items():
        ExchangeRate.objects.update_or_create(
            currency=code, defaults={"rate": rate, "published_on": day}
        )
    return len(found)


def _fetch() -> dict[str, tuple[Decimal, date]]:
    codes = [code for code in CURRENCIES if code != EURO]
    try:
        answer = requests.get(
            f"{settings.EXCHANGE_RATES_URL}/v2/rates",
            params={
                "providers": "ecb",
                "base": EURO,
                "quotes": ",".join(codes),
            },
            timeout=10,
            allow_redirects=False,
        )
        answer.raise_for_status()
        rows = answer.json(parse_float=Decimal, parse_int=Decimal)
    except (requests.RequestException, ValueError) as error:
        raise Unavailable("The exchange rate service cannot be reached.") from error
    try:
        found = {
            row["quote"]: (_rate(row["rate"]), date.fromisoformat(row["date"]))
            for row in rows
            if row["base"] == EURO and row["quote"] in codes
        }
    except (TypeError, KeyError, ValueError, ArithmeticError) as error:
        raise Unavailable("The exchange rate service gave no usable answer.") from error
    if not found:
        raise Unavailable("The exchange rate service gave no usable answer.")
    return found


def _rate(value: Any) -> Decimal:
    rate = Decimal(value).quantize(Decimal("0.000001"))
    if not 0 < rate < 10**8:
        raise ValueError("Not a possible exchange rate")
    return rate
