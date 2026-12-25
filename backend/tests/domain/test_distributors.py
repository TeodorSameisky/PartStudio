from dataclasses import replace
from datetime import timedelta

import pytest
from django.utils import timezone

from partstudio.core.errors import Denied, Unavailable
from partstudio.domain.manufacturers.makers import update_manufacturer
from partstudio.domain.pricing.distributors import (
    can_connect,
    check,
    configure,
    connected,
    delete_expired,
    get_prices,
    kept_prices,
    turned_off,
)
from partstudio.domain.pricing.models import CachedPrice, Provider
from partstudio.domain.pricing.providers import CONNECTIONS
from partstudio.domain.pricing.providers.base import Found
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import RolePrivilege
from tests import world

OFFER = Found("541-10.0KHCT", "https://example.com/p", 5000, "EUR", [(1, "0.09"), (100, "0.012")])


@pytest.fixture
def item(ada):
    return world.new_mpn(ada)


@pytest.fixture
def calls(monkeypatch, boss):
    """Two connected stand-ins: DigiKey keeps prices a week, Mouser a day."""
    asked: list[str] = []
    for code, hours in (("digikey", 168), ("mouser", 24)):
        answer_with(monkeypatch, code, lambda wanted, code=code: asked.append(code) or [OFFER])
        configure(boss, Provider.objects.get(code=code), enabled=True, cache_hours=hours)
    return asked


def answer_with(monkeypatch, code, ask):
    monkeypatch.setitem(CONNECTIONS, code, replace(CONNECTIONS[code], ask=ask, keys=()))


def age(hours):
    CachedPrice.objects.update(fetched_at=timezone.now() - timedelta(hours=hours))


def shown(actor, item):
    return [answer.provider.code for answer in get_prices(actor, item) if answer.offers]


def test_each_provider_has_its_own_time(ada, item, calls):
    get_prices(ada, item, ask="all")
    assert shown(ada, item) == ["digikey", "mouser"]
    age(25)
    assert shown(ada, item) == ["digikey"]
    age(169)
    assert shown(ada, item) == []
    assert delete_expired() == 2 and not CachedPrice.objects.exists()
    assert calls == ["digikey", "mouser"]  # looking never asks a provider


def test_only_missing_prices_are_asked_for(ada, item, calls):
    get_prices(ada, item, ask="missing")
    get_prices(ada, item, ask="missing")
    assert calls == ["digikey", "mouser"]
    age(25)
    get_prices(ada, item, ask="missing")
    assert calls == ["digikey", "mouser", "mouser"]  # DigiKey's prices are still kept


def test_a_shorter_time_deletes_prices_at_once(ada, boss, item, calls):
    get_prices(ada, item, ask="all")
    age(10)
    configure(boss, Provider.objects.get(code="digikey"), enabled=True, cache_hours=5)
    configure(boss, Provider.objects.get(code="mouser"), enabled=False, cache_hours=24)
    assert not CachedPrice.objects.exists()


def test_zero_hours_keeps_nothing(ada, boss, item, calls):
    for provider in connected():
        configure(boss, provider, enabled=True, cache_hours=0)
    answers = get_prices(ada, item, ask="all")
    assert [answer.offers for answer in answers] == [[OFFER], [OFFER]]
    assert not CachedPrice.objects.exists()


def test_one_failing_provider_does_not_hide_the_other(ada, item, calls, monkeypatch):
    def limit(wanted):
        raise Unavailable("Daily limit reached.")

    answer_with(monkeypatch, "digikey", limit)
    first, second = get_prices(ada, item, ask="all")
    assert first.error == "Daily limit reached." and second.offers == [OFFER]
    answer_with(monkeypatch, "mouser", lambda wanted: 1 / 0)
    _, second = get_prices(ada, item, ask="all")
    assert "usable answer" in second.error and not second.offers


def test_no_distributor_is_asked_for_a_custom_part(ada, calls):
    item = world.new_mpn(ada, "XFMR-1", custom_made=True)
    assert get_prices(ada, item, ask="all") == [] and not calls


def test_new_spellings_ask_again(ada, item, calls):
    """The names of the manufacturer decide which articles belong to an MPN."""
    get_prices(ada, item, ask="all")
    update_manufacturer(ada, item.manufacturer, name="Vishay", add="Dale", reason="Same")
    assert not CachedPrice.objects.exists()


def test_prices_for_several_mpns(ada, item, calls):
    other = world.new_mpn(ada, "OTHER")
    get_prices(ada, item, ask="all")
    found = kept_prices(ada, [item, other])
    assert list(found) == [item.pk] and len(found[item.pk]) == 2


def test_settings_are_for_administrators(ada, boss, calls):
    provider = Provider.objects.get(code="digikey")
    configure(boss, provider, enabled=False, cache_hours=168)
    event = AuditEvent.objects.latest("at")
    assert (event.before, event.after) == ({"enabled": True}, {"enabled": False})
    assert [one.code for one in connected()] == ["mouser"]
    assert [one.code for one in turned_off()] == ["digikey"]
    for call in (
        lambda: configure(ada, provider, enabled=True, cache_hours=1),
        lambda: check(ada, provider),
    ):
        with pytest.raises(Denied):
            call()
    farnell = Provider.objects.get(code="farnell")
    assert not can_connect(farnell)
    with pytest.raises(Unavailable, match="keys"):
        check(boss, farnell)


def test_only_the_administrator_role_gets_the_privilege(db):
    roles = RolePrivilege.objects.filter(privilege="price.manage")
    assert [grant.role.name for grant in roles] == ["Administrator"]
