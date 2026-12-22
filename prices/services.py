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


def get_prices(actor, item, *, fetch=False):
    """Prices per provider. Without `fetch`, only what is still kept."""
    require(actor, Privilege.PART_VIEW)
    delete_expired()
    kept = {
        price.provider_id: price for price in CachedPrice.objects.filter(manufacturer_part=item)
    }
    if fetch:
        return _fetch(list(connected()), item)
    answers = []
    for provider in connected():
        if provider.pk in kept:
            price = kept[provider.pk]
            answers.append(Answer(provider, price.offers, price.fetched_at))
        else:
            answers.append(Answer(provider))
    return answers


def check(actor, provider):
    """Ask for a very common part. Returns an error message, empty if the provider answers."""
    require(actor, Privilege.PRICE_MANAGE)
    return _ask(provider, Wanted("LM358DR", "Texas Instruments", ("Texas Instruments",))).error


def _fetch(providers, item):
    names = tuple(item.manufacturer.names.values_list("name", flat=True))
    wanted = Wanted(item.mpn, item.manufacturer.name, names)
    # At the same time, so a slow provider does not add to the others.
    with ThreadPoolExecutor(max_workers=max(len(providers), 1)) as pool:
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
