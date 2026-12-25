"""Exchange rates of the European Central Bank, from the Frankfurter API.

Only currency codes are sent. If it cannot be reached, the last known rates stay in use.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import requests
from django.conf import settings
from django.utils import timezone

from partstudio.core.errors import Unavailable
from partstudio.core.money import CURRENCIES
from partstudio.domain.pricing.models import ExchangeRate
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

OLD = timedelta(days=7)  # the bank publishes on every working day


def foreign_currencies() -> list[str]:
    return [code for code in CURRENCIES if code != settings.COST_CURRENCY]


def exchange_rates() -> dict[str, Decimal]:
    """How much of each currency one unit of the company's currency buys."""
    rates = {rate.currency: rate.rate for rate in ExchangeRate.objects.all()}
    rates[settings.COST_CURRENCY] = Decimal(1)
    return rates


def is_old(rate: ExchangeRate) -> bool:
    return rate.published_on < timezone.localdate() - OLD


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
    codes = foreign_currencies()
    try:
        answer = requests.get(
            f"{settings.EXCHANGE_RATES_URL}/v2/rates",
            params={
                "providers": "ecb",
                "base": settings.COST_CURRENCY,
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
            if row["base"] == settings.COST_CURRENCY and row["quote"] in codes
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
