"""How much each provider may be asked, and how much of that is used.

What a provider counts is a fact about its connection: most count the requests of a day, Octopart
the parts that it sends in a month. How many it allows depends on the contract, so it is a setting.

Only what PartStudio itself asked is known here. A provider may count more than that, or begin its
day at another hour. Then it refuses, and people read why.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import F
from django.utils import timezone

from partstudio.domain.pricing.models import Provider, ProviderUsage
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Counted, Period

HISTORY = {Period.DAY: 30, Period.MONTH: 12}  # so many days or months are shown


@dataclass(frozen=True)
class Used:
    """What was used in one day or one month."""

    begins: date
    amount: int


@dataclass(frozen=True)
class Usage:
    quota: int | None  # nothing: there is none
    counted: Counted
    period: Period
    history: list[Used]  # the oldest first, the present day or month last

    @property
    def now(self) -> int:
        return self.history[-1].amount

    @property
    def used_up(self) -> bool:
        return self.quota is not None and self.now >= self.quota


def usage_of(provider: Provider, *, history: bool = False) -> Usage:
    """What was used in the present day or month and, if wanted, in those before it."""
    connection = CONNECTIONS.get(provider.code)
    counted = connection.counted if connection else Counted.REQUESTS
    period = connection.period if connection else Period.DAY
    days = _begins(period, HISTORY[period] if history else 1)
    amounts = Counter[date]()
    rows = ProviderUsage.objects.filter(provider=provider, day__gte=days[0])
    for day, used in rows.values_list("day", "used"):
        amounts[_begin(day, period)] += used
    return Usage(provider.quota, counted, period, [Used(day, amounts[day]) for day in days])


def refusal_of(provider: Provider) -> str:
    """Why the provider is not asked now, or nothing if it may be asked.

    Questions on their way are not counted yet. So several people who ask at the same moment can
    use a few more than the quota.
    """
    usage = usage_of(provider)
    if not usage.used_up:
        return ""
    again = "tomorrow" if usage.period == Period.DAY else "next month"
    return (
        f"The quota of {usage.quota:,} {usage.counted} per {usage.period} is used up. "
        f"PartStudio asks this provider again {again}."
    )


def count_used(provider: Provider, amount: int) -> None:
    """Add what a question used, whatever came of it."""
    if amount:
        ProviderUsage.objects.update_or_create(
            provider=provider,
            day=timezone.localdate(),
            defaults={"used": F("used") + amount},  # so that nobody's question gets lost
            create_defaults={"used": amount},
        )


def _begin(day: date, period: Period) -> date:
    return day.replace(day=1) if period == Period.MONTH else day


def _begins(period: Period, number: int) -> list[date]:
    """When the present day or month and those before it began, the oldest first."""
    found = [_begin(timezone.localdate(), period)]
    while len(found) < number:
        found.append(_begin(found[-1] - timedelta(days=1), period))
    return found[::-1]
