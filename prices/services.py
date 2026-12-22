"""Fetch prices and keep them only as long as each provider's setting allows."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from prices.models import CachedPrice, Provider
from prices.providers import CONNECTIONS, PriceError, Wanted

logger = logging.getLogger(__name__)


@dataclass
class Answer:
    provider: Provider
    offers: list = field(default_factory=list)
    fetched_at: datetime | None = None
    error: str = ""


def _settings(provider):
    return {"enabled": provider.enabled, "cache_hours": provider.cache_hours}


@transaction.atomic
def configure(actor, provider, *, enabled, cache_hours):
    require(actor, Privilege.PRICE_MANAGE)
    provider = Provider.objects.select_for_update().get(pk=provider.pk)
    before = _settings(provider)
    provider.enabled, provider.cache_hours = enabled, cache_hours
    provider.full_clean()
    provider.save()
    after = _settings(provider)
    if before != after:
        record(actor, "provider.changed", provider, before=before, after=after)
    delete_expired()  # a shorter time applies to prices already kept
    return provider


def delete_expired():
    """Delete every price older than its provider's current setting."""
    expired = Q(pk__in=[])
    for provider in Provider.objects.all():
        old = Q(provider=provider)
        if provider.enabled:
            old &= Q(fetched_at__lte=timezone.now() - timedelta(hours=provider.cache_hours))
        expired |= old
    return CachedPrice.objects.filter(expired).delete()[0]


def connected():
    return Provider.objects.filter(enabled=True, code__in=CONNECTIONS)


def turned_off(user):
    """Providers that could be asked but are turned off, for people who can change that."""
    if Privilege.PRICE_MANAGE not in user.privileges:
        return []
    return list(Provider.objects.filter(enabled=False, code__in=CONNECTIONS))


def get_prices(actor, item, *, ask=""):
    """Prices per provider: only what is kept, or ask the "missing" or "all" providers."""
    require(actor, Privilege.PART_VIEW)
    delete_expired()
    if item.custom_made:  # no distributor sells it, so a match would be another part
        return []
    providers = list(connected())
    answers = {
        price.provider_id: Answer(price.provider, price.offers, price.fetched_at)
        for price in CachedPrice.objects.filter(manufacturer_part=item).select_related("provider")
    }
    if ask:
        wanted = [p for p in providers if ask == "all" or p.pk not in answers]
        answers |= {answer.provider.pk: answer for answer in _fetch(wanted, item)}
    return [answers.get(provider.pk) or Answer(provider) for provider in providers]


def kept_prices(actor, items):
    """The kept answers for several MPNs: {id: answers}. This never asks a distributor."""
    require(actor, Privilege.PART_VIEW)
    delete_expired()
    found = {}
    for price in CachedPrice.objects.filter(
        manufacturer_part__in=items, manufacturer_part__custom_made=False, provider__in=connected()
    ).select_related("provider"):
        answer = Answer(price.provider, price.offers, price.fetched_at)
        found.setdefault(price.manufacturer_part_id, []).append(answer)
    return found


def forget(manufacturer):
    """Delete the kept prices of its MPNs, because its known names changed."""
    CachedPrice.objects.filter(manufacturer_part__manufacturer=manufacturer).delete()


def check(actor, provider):
    """Ask for a very common part. Returns an error message, empty if the provider answers."""
    require(actor, Privilege.PRICE_MANAGE)
    return _ask(provider, Wanted("LM358DR", "Texas Instruments", ("Texas Instruments",))).error


def _fetch(providers, item):
    if not providers:
        return []
    names = tuple(item.manufacturer.names.values_list("name", flat=True))
    wanted = Wanted(item.mpn, item.manufacturer.name, names)
    # At the same time, so a slow provider does not add to the others.
    with ThreadPoolExecutor(max_workers=len(providers)) as pool:
        answers = list(pool.map(lambda provider: _ask(provider, wanted), providers))
    for answer in answers:
        if answer.provider.cache_hours and not answer.error:
            CachedPrice.objects.update_or_create(
                provider=answer.provider,
                manufacturer_part=item,
                defaults={"offers": answer.offers, "fetched_at": answer.fetched_at},
            )
    return answers


def _ask(provider, wanted):
    """Runs in its own thread, so it must not use the database."""
    try:
        return Answer(provider, CONNECTIONS[provider.code](wanted), timezone.now())
    except PriceError as error:
        return Answer(provider, error=str(error))
    except Exception:
        logger.exception("Price request to %s failed", provider)
        return Answer(provider, error="The provider did not give a usable answer.")
