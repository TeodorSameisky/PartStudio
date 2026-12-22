"""Exchange rates of the European Central Bank, from the Frankfurter API.

Only currency codes are sent. If it cannot be reached, the last known rates stay in use.
"""

import logging
from datetime import date
from decimal import Decimal

import requests
from django.conf import settings
from django.core.cache import cache

from accounts.privileges import Privilege
from accounts.services import require
from costs.models import Currency, ExchangeRate

logger = logging.getLogger(__name__)

CHECKED = "exchange-rates-checked"
AGAIN = 6 * 60 * 60  # seconds; the bank publishes once every working day
AFTER_ERROR = 10 * 60


class RatesError(Exception):
    pass


def wanted():
    return [code for code in Currency.values if code != settings.COST_CURRENCY]


def exchange_rates():
    """How much of each currency one unit of the company's currency buys."""
    # Only one request asks, and a page never waits for a service that just failed.
    if settings.EXCHANGE_RATES_URL and cache.add(CHECKED, True, AFTER_ERROR):
        try:
            _update()
        except RatesError:
            logger.warning("Exchange rates could not be updated", exc_info=True)
    rates = {rate.currency: rate.rate for rate in ExchangeRate.objects.all()}
    rates[settings.COST_CURRENCY] = Decimal(1)
    return rates


def refresh(actor):
    """Ask now. Raises RatesError with a text for the user."""
    require(actor, Privilege.PRICE_MANAGE)
    if not settings.EXCHANGE_RATES_URL:
        raise RatesError("Exchange rates are turned off in the settings of this server.")
    _update()


def _update():
    for code, (rate, day) in _fetch().items():
        ExchangeRate.objects.update_or_create(
            currency=code, defaults={"rate": rate, "published_on": day}
        )
    cache.set(CHECKED, True, AGAIN)


def _fetch():
    codes = wanted()
    try:
        answer = requests.get(
            f"{settings.EXCHANGE_RATES_URL.rstrip('/')}/v2/rates",
            params={
                "providers": "ecb",
                "base": settings.COST_CURRENCY,
                "quotes": ",".join(codes),
            },
            timeout=5,
            allow_redirects=False,
        )
        answer.raise_for_status()
        rows = answer.json(parse_float=Decimal, parse_int=Decimal)
    except (requests.RequestException, ValueError) as error:
        raise RatesError("The exchange rate service cannot be reached.") from error
    try:
        found = {
            row["quote"]: (_rate(row["rate"]), date.fromisoformat(row["date"]))
            for row in rows
            if row["base"] == settings.COST_CURRENCY and row["quote"] in codes
        }
    except (TypeError, KeyError, ValueError, ArithmeticError) as error:
        raise RatesError("The exchange rate service gave no usable answer.") from error
    if not found:
        raise RatesError("The exchange rate service gave no usable answer.")
    return found


def _rate(value):
    rate = Decimal(value).quantize(Decimal("0.000001"))
    if not 0 < rate < 10**8:
        raise ValueError("Not a possible exchange rate")
    return rate
