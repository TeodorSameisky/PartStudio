"""Ask distributors for prices and keep the answers only as long as their settings allow."""

import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from itertools import repeat
from typing import Any, Literal
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet
from django.dispatch import receiver
from django.utils import timezone

from partstudio.core.errors import Unavailable
from partstudio.core.models import lock
from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerPart
from partstudio.domain.manufacturers.signals import manufacturer_changed
from partstudio.domain.pricing.models import CachedPrice, Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found, Meter, Wanted
from partstudio.domain.pricing.quota import count_used, refusal_of
from partstudio.domain.pricing.rates import company_currency
from partstudio.platform.audit.log import record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

logger = logging.getLogger(__name__)


@dataclass
class ProviderAnswer:
    provider: Provider
    offers: list[Found] = field(default_factory=list)
    fetched_at: datetime | None = None  # nothing: never asked
    error: str = ""


# --- Settings --------------------------------------------------------------


def _state(provider: Provider) -> dict[str, Any]:
    return {
        "enabled": provider.enabled,
        "cache_hours": provider.cache_hours,
        "quota": provider.quota,
    }


@transaction.atomic
def configure(
    actor: User, provider: Provider, *, enabled: bool, cache_hours: int, quota: int | None
) -> Provider:
    require(actor, Privilege.PRICE_MANAGE)
    provider = lock(provider)
    before = _state(provider)
    provider.enabled, provider.cache_hours, provider.quota = enabled, cache_hours, quota
    provider.full_clean()
    provider.save()
    record_change(actor, "price_provider.changed", provider, before, _state(provider))
    delete_expired()  # a shorter time applies to prices already kept
    return provider


def can_connect(provider: Provider) -> bool:
    """Its access keys are set on this server."""
    return provider.code in CONNECTIONS and CONNECTIONS[provider.code].has_keys


def connected() -> list[Provider]:
    """The providers that are asked."""
    return [provider for provider in Provider.objects.filter(enabled=True) if can_connect(provider)]


def turned_off() -> list[Provider]:
    """Providers that could be asked but are turned off."""
    return [item for item in Provider.objects.filter(enabled=False) if can_connect(item)]


def check(actor: User, provider: Provider) -> None:
    """Ask for a very common part. Raises Unavailable if the provider does not answer."""
    require(actor, Privilege.PRICE_MANAGE)
    if not can_connect(provider):
        raise Unavailable("The access keys of this provider are not set.")
    if refusal := refusal_of(provider):
        raise Unavailable(refusal)
    maker = "Texas Instruments"
    (answer,) = _ask([provider], Wanted("LM358DR", maker, (maker,), company_currency()))
    if answer.error:
        raise Unavailable(answer.error)


# --- Kept prices -----------------------------------------------------------


def _fresh(providers: Iterable[Provider]) -> QuerySet[CachedPrice]:
    now, wanted = timezone.now(), Q(pk__in=[])
    for provider in providers:
        oldest = now - timedelta(hours=provider.cache_hours)
        wanted |= Q(provider=provider, fetched_at__gt=oldest)
    fresh = CachedPrice.objects.filter(wanted, manufacturer_part__custom_made=False)
    return fresh.select_related("provider")


def delete_expired() -> int:
    """Delete every price older than its provider's current setting."""
    kept = _fresh(Provider.objects.filter(enabled=True))
    return CachedPrice.objects.exclude(pk__in=kept.values("pk")).delete()[0]


@receiver(manufacturer_changed)
def forget(manufacturer: Manufacturer, **kwargs: Any) -> None:
    """The names decide which articles belong to an MPN, so the answers may be different now."""
    CachedPrice.objects.filter(manufacturer_part__manufacturer=manufacturer).delete()


def _read(price: CachedPrice) -> ProviderAnswer:
    offers = [
        Found(**{**row, "breaks": [(quantity, text) for quantity, text in row["breaks"]]})
        for row in price.offers
    ]
    return ProviderAnswer(price.provider, offers, price.fetched_at)


def kept_prices(actor: User, items: Iterable[ManufacturerPart]) -> dict[UUID, list[ProviderAnswer]]:
    """The kept answers for several MPNs, by their ID. This never asks a distributor."""
    require(actor, Privilege.PART_VIEW)
    found: dict[UUID, list[ProviderAnswer]] = {}
    for price in _fresh(connected()).filter(manufacturer_part__in=[item.pk for item in items]):
        found.setdefault(price.manufacturer_part_id, []).append(_read(price))
    return found


def get_prices(
    actor: User, item: ManufacturerPart, *, ask: Literal["", "missing", "all"] = ""
) -> list[ProviderAnswer]:
    """One answer per provider: only what is kept, or ask the missing or all providers."""
    require(actor, Privilege.PART_VIEW)
    if item.custom_made:  # no distributor sells it, so a match would be another part
        return []
    providers = connected()
    answers = {answer.provider: answer for answer in kept_prices(actor, [item]).get(item.pk, [])}
    if ask:
        wanted = [one for one in providers if ask == "all" or one not in answers]
        refused = {one: refusal for one in wanted if (refusal := refusal_of(one))}
        for one, refusal in refused.items():
            # Nobody asks it now, so what is kept from earlier still counts.
            answers[one] = replace(answers.get(one) or ProviderAnswer(one), error=refusal)
        asked = _fetch([one for one in wanted if one not in refused], item)
        answers |= {answer.provider: answer for answer in asked}
    return [answers.get(provider) or ProviderAnswer(provider) for provider in providers]


# --- Asking ----------------------------------------------------------------


def _fetch(providers: Sequence[Provider], item: ManufacturerPart) -> list[ProviderAnswer]:
    if not providers:
        return []
    names = tuple(item.manufacturer.names.values_list("name", flat=True))
    answers = _ask(providers, Wanted(item.mpn, item.manufacturer.name, names, company_currency()))
    for answer in answers:
        if answer.provider.cache_hours and not answer.error:
            CachedPrice.objects.update_or_create(
                provider=answer.provider,
                manufacturer_part=item,
                defaults={
                    "offers": [asdict(offer) for offer in answer.offers],
                    "fetched_at": answer.fetched_at,
                },
            )
    return answers


def _ask(providers: Sequence[Provider], wanted: Wanted) -> list[ProviderAnswer]:
    """Ask all of them at the same time, so a slow one does not add to the others."""
    meters = [Meter() for _ in providers]
    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        answers = list(pool.map(_ask_one, providers, repeat(wanted), meters))
    for provider, meter in zip(providers, meters, strict=True):
        count_used(provider, meter.used)
    return answers


def _ask_one(provider: Provider, wanted: Wanted, meter: Meter) -> ProviderAnswer:
    """Runs in its own thread, so it must not use the database."""
    try:
        offers = CONNECTIONS[provider.code].ask(wanted, meter)
        return ProviderAnswer(provider, offers, timezone.now())
    except Unavailable as error:
        return ProviderAnswer(provider, error=str(error))
    except Exception:
        logger.exception("Price request to %s failed", provider)
        return ProviderAnswer(provider, error="The provider did not give a usable answer.")
