from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, timedelta

import pytest
from django.db import connection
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
from partstudio.domain.pricing.quota import Used, count_used, refusal_of, usage_of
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

    def stand_in(code):
        def ask(wanted, meter):
            asked.append(code)
            meter.used += 1
            return [OFFER]

        return ask

    for code, hours in (("digikey", 168), ("mouser", 24)):
        answer_with(monkeypatch, code, stand_in(code))
        change(boss, code, cache_hours=hours)
    return asked


def answer_with(monkeypatch, code, ask):
    monkeypatch.setitem(CONNECTIONS, code, replace(CONNECTIONS[code], ask=ask, keys=()))


def change(actor, code, *, enabled=True, cache_hours=24, quota=None):
    provider = Provider.objects.get(code=code)
    configure(actor, provider, enabled=enabled, cache_hours=cache_hours, quota=quota)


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
    change(boss, "digikey", cache_hours=5)
    change(boss, "mouser", enabled=False)
    assert not CachedPrice.objects.exists()


def test_zero_hours_keeps_nothing(ada, boss, item, calls):
    for provider in connected():
        change(boss, provider.code, cache_hours=0)
    answers = get_prices(ada, item, ask="all")
    assert [answer.offers for answer in answers] == [[OFFER], [OFFER]]
    assert not CachedPrice.objects.exists()


def test_one_failing_provider_does_not_hide_the_other(ada, item, calls, monkeypatch):
    def limit(wanted, meter):
        raise Unavailable("Daily limit reached.")

    answer_with(monkeypatch, "digikey", limit)
    first, second = get_prices(ada, item, ask="all")
    assert first.error == "Daily limit reached." and second.offers == [OFFER]
    answer_with(monkeypatch, "mouser", lambda wanted, meter: 1 / 0)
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
    configure(boss, provider, enabled=False, cache_hours=168, quota=500)
    event = AuditEvent.objects.latest("at")
    assert event.before == {"enabled": True, "quota": None}
    assert event.after == {"enabled": False, "quota": 500}
    assert [one.code for one in connected()] == ["mouser"]
    assert [one.code for one in turned_off()] == ["digikey"]
    for call in (
        lambda: configure(ada, provider, enabled=True, cache_hours=1, quota=1),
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


# --- Quota -----------------------------------------------------------------


def used(code):
    return usage_of(Provider.objects.get(code=code)).now


@pytest.fixture
def on_day(monkeypatch):
    return lambda *day: monkeypatch.setattr(timezone, "localdate", lambda: date(*day))


def test_the_usual_quota_is_there_from_the_start(db):
    found = dict(Provider.objects.values_list("code", "quota"))
    assert found == {"digikey": 1000, "mouser": 1000, "farnell": 1000, "nexar": None}


def test_every_question_counts(ada, boss, item, calls):
    get_prices(ada, item, ask="all")
    get_prices(ada, item, ask="missing")  # nothing was missing
    check(boss, Provider.objects.get(code="digikey"))
    assert (used("digikey"), used("mouser")) == (2, 1)


def test_a_question_counts_even_if_it_fails(ada, item, calls, monkeypatch):
    def broken(wanted, meter):
        meter.used += 1
        raise Unavailable("Cannot be reached.")

    answer_with(monkeypatch, "digikey", broken)
    get_prices(ada, item, ask="all")
    assert used("digikey") == 1


def test_nobody_is_asked_beyond_the_quota(ada, boss, item, calls):
    change(boss, "digikey", quota=1)
    get_prices(ada, item, ask="all")
    digikey, mouser = get_prices(ada, item, ask="all")
    assert calls == ["digikey", "mouser", "mouser"]
    assert "quota of 1 requests per day is used up" in digikey.error
    assert digikey.offers == [OFFER] and not mouser.error  # what is kept is still shown
    digikey, _ = get_prices(ada, world.new_mpn(ada, "OTHER"), ask="missing")
    assert "again tomorrow" in digikey.error and not digikey.offers
    with pytest.raises(Unavailable, match="used up"):
        check(boss, Provider.objects.get(code="digikey"))
    assert used("digikey") == 1
    change(boss, "digikey", quota=None)
    digikey, _ = get_prices(ada, item, ask="all")
    assert not digikey.error and used("digikey") == 2


def test_a_new_day_or_month_begins_at_zero(db, on_day):
    digikey, octopart = (Provider.objects.get(code=code) for code in ("digikey", "nexar"))
    for month, day in ((1, 31), (2, 27), (2, 28)):
        on_day(2026, month, day)
        count_used(digikey, 10)
        count_used(octopart, 3)
    assert usage_of(digikey).now == 10 and usage_of(octopart).now == 6
    octopart.quota = 6
    assert "6 parts per month" in refusal_of(octopart) and "next month" in refusal_of(octopart)
    on_day(2026, 3, 1)
    assert usage_of(digikey).now == usage_of(octopart).now == 0 and not refusal_of(octopart)


def test_the_history_has_every_day_or_month(db, on_day):
    digikey, octopart = (Provider.objects.get(code=code) for code in ("digikey", "nexar"))
    for month, day in ((1, 30), (1, 31), (2, 28)):
        on_day(2026, month, day)
        count_used(digikey, 10)
        count_used(octopart, 3)
    on_day(2026, 3, 1)
    days = usage_of(digikey, history=True).history
    assert len(days) == 30 and days[0] == Used(date(2026, 1, 31), 10)
    assert days[1] == Used(date(2026, 2, 1), 0)
    assert days[-2:] == [Used(date(2026, 2, 28), 10), Used(date(2026, 3, 1), 0)]
    months = usage_of(octopart, history=True).history
    assert len(months) == 12 and months[0] == Used(date(2025, 4, 1), 0)
    assert [one.amount for one in months[-3:]] == [6, 3, 0]


def test_no_question_gets_lost_when_many_ask_at_once(committed_db):
    provider = Provider.objects.get(code="digikey")

    def work(amount):
        try:
            count_used(provider, amount)
        finally:
            connection.close()

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(work, [1] * 40))
    assert used("digikey") == 40
