"""Fetch prices and keep them only as long as each provider's setting allows."""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from prices.models import CachedPrice, Provider
from prices.providers import CONNECTIONS, PriceError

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
    deleted = 0
    for provider in Provider.objects.all():
        prices = CachedPrice.objects.filter(provider=provider)
        if provider.enabled:
            limit = timezone.now() - timedelta(hours=provider.cache_hours)
            prices = prices.filter(fetched_at__lte=limit)
        deleted += prices.delete()[0]
    return deleted


def connected():
    return Provider.objects.filter(enabled=True, code__in=CONNECTIONS)


def get_prices(actor, item, *, fetch=False):
    """Prices per provider. Without `fetch`, only what is still kept."""
    require(actor, Privilege.PART_VIEW)
    delete_expired()
    kept = {
        price.provider_id: price for price in CachedPrice.objects.filter(manufacturer_part=item)
    }
    answers = []
    for provider in connected():
        if fetch:
            answers.append(_fetch(provider, item))
        elif provider.pk in kept:
            price = kept[provider.pk]
            answers.append(Answer(provider, price.offers, price.fetched_at))
        else:
            answers.append(Answer(provider))
    return answers


def _fetch(provider, item):
    try:
        offers = CONNECTIONS[provider.code](item)
    except PriceError as error:
        return Answer(provider, error=str(error))
    except Exception:
        logger.exception("Price request to %s failed", provider)
        return Answer(provider, error="The provider did not give a usable answer.")
    now = timezone.now()
    if provider.cache_hours:
        CachedPrice.objects.update_or_create(
            provider=provider,
            manufacturer_part=item,
            defaults={"offers": offers, "fetched_at": now},
        )
    return Answer(provider, offers, now)
