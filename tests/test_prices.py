from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from accounts.models import RolePrivilege
from audit.models import AuditEvent
from prices import services
from prices.models import CachedPrice, Provider
from prices.providers import CONNECTIONS, PriceError
from sources.services import create_mpn

OFFER = {
    "sku": "541-10.0KHCT",
    "url": "https://example.com/p",
    "stock": 5000,
    "currency": "EUR",
    "breaks": [[1, "0.09"], [100, "0.012"]],
}


@pytest.fixture
def admin(make_user):
    return make_user("admin", "part.view", "price.manage")


@pytest.fixture
def item(make_user):
    actor = make_user("ada", "source.draft")
    return create_mpn(actor, manufacturer="Vishay", mpn="CRCW0603", confirmed=True)


@pytest.fixture
def calls(monkeypatch, admin):
    """Two connected stand-ins: DigiKey keeps prices a week, Mouser a day."""
    asked = []
    for code, hours in (("digikey", 168), ("mouser", 24)):
        monkeypatch.setitem(
            CONNECTIONS, code, lambda item, code=code: asked.append(code) or [OFFER]
        )
        services.configure(admin, Provider.objects.get(code=code), enabled=True, cache_hours=hours)
    return asked


def age(hours):
    CachedPrice.objects.update(fetched_at=timezone.now() - timedelta(hours=hours))


def shown(admin, item):
    return [a.provider.code for a in services.get_prices(admin, item) if a.offers]


def test_each_provider_has_its_own_cache_time(admin, item, calls):
    services.get_prices(admin, item, ask="all")
    assert shown(admin, item) == ["digikey", "mouser"]
    age(25)
    assert shown(admin, item) == ["digikey"]
    age(169)
    assert shown(admin, item) == []
    assert not CachedPrice.objects.exists()  # deleted, not just hidden
    assert calls == ["digikey", "mouser"]  # looking never asks a provider


def test_shorter_time_deletes_prices_at_once(admin, item, calls):
    services.get_prices(admin, item, ask="all")
    age(10)
    services.configure(admin, Provider.objects.get(code="digikey"), enabled=True, cache_hours=5)
    services.configure(admin, Provider.objects.get(code="mouser"), enabled=False, cache_hours=24)
    assert not CachedPrice.objects.exists()


def test_zero_hours_keeps_nothing(admin, item, calls):
    for provider in services.connected():
        services.configure(admin, provider, enabled=True, cache_hours=0)
    answers = services.get_prices(admin, item, ask="all")
    assert [answer.offers for answer in answers] == [[OFFER], [OFFER]]
    assert not CachedPrice.objects.exists()


def test_one_failing_provider_does_not_hide_the_other(admin, item, calls, monkeypatch):
    def limit(item):
        raise PriceError("Daily limit reached.")

    monkeypatch.setitem(CONNECTIONS, "digikey", limit)
    monkeypatch.setitem(CONNECTIONS, "mouser", lambda item: 1 / 0)
    first, second = services.get_prices(admin, item, ask="all")
    assert first.error == "Daily limit reached."
    assert second.error and not second.offers


def test_command_deletes_expired_prices(admin, item, calls, capsys):
    services.get_prices(admin, item, ask="all")
    age(25)
    call_command("delete_expired_prices")
    assert "1 expired" in capsys.readouterr().out
    assert CachedPrice.objects.get().provider_id == "digikey"


def test_admin_configures_providers(client, admin):
    client.force_login(admin)
    url = reverse("provider_edit", args=["digikey"])
    assert client.post(url, {"cache_hours": 168, "enabled": "on"}).status_code == 302
    assert Provider.objects.get(code="digikey").cache_hours == 168
    assert "168 hours" in client.get(reverse("provider_list")).content.decode()
    assert AuditEvent.objects.get().after == {"enabled": True, "cache_hours": 168}
    for wrong in (-1, 9000, ""):
        assert client.post(url, {"cache_hours": wrong}).status_code == 200


def test_configuring_needs_the_privilege(client, make_user):
    user = make_user("user", "part.view", "source.approve")
    client.force_login(user)
    assert client.get(reverse("provider_list")).status_code == 403
    with pytest.raises(PermissionDenied):
        services.configure(user, Provider.objects.first(), enabled=True, cache_hours=1)


def test_only_the_administrator_role_gets_the_privilege(db):
    roles = RolePrivilege.objects.filter(privilege="price.manage")
    assert [grant.role.name for grant in roles] == ["Administrator"]


def test_too_long_cache_time_is_refused(admin):
    with pytest.raises(ValidationError):
        services.configure(admin, Provider.objects.first(), enabled=True, cache_hours=8761)


def test_prices_on_the_mpn_page(client, admin, item, calls):
    client.force_login(admin)
    page = reverse("mpn_detail", args=[item.pk])
    assert "Getting prices" in client.get(page).content.decode()
    assert not calls  # the page itself does not wait for a provider
    assert "0.012 EUR" in client.post(page, {"task": "prices"}).content.decode()


def test_no_price_section_without_a_connection(client, admin, item):
    client.force_login(admin)
    assert "Prices</h2>" not in client.get(reverse("mpn_detail", args=[item.pk])).content.decode()


def test_missing_prices_are_loaded_after_the_page(client, admin, item, calls):
    client.force_login(admin)
    page, prices = (reverse(name, args=[item.pk]) for name in ("mpn_detail", "mpn_prices"))
    assert f'data-load="{prices}"' in client.get(page).content.decode()
    shown = client.get(prices).content.decode()
    assert "0.012 EUR" in shown and "data-load" not in shown and "<html" not in shown
    assert calls == ["digikey", "mouser"]
    assert "data-load" not in client.get(page).content.decode()  # kept prices are enough
    age(25)
    client.get(prices)
    assert calls == ["digikey", "mouser", "mouser"]  # DigiKey's prices are still kept


def test_a_failing_provider_is_not_asked_in_a_loop(client, admin, item, calls, monkeypatch):
    monkeypatch.setitem(CONNECTIONS, "digikey", lambda item: 1 / 0)
    client.force_login(admin)
    shown = client.get(reverse("mpn_prices", args=[item.pk])).content.decode()
    assert "usable answer" in shown and "data-load" not in shown


def test_administrators_see_that_a_provider_is_turned_off(client, admin, make_user, item, calls):
    Provider.objects.filter(code="digikey").update(enabled=False)
    page = reverse("mpn_detail", args=[item.pk])
    for user, seen in ((admin, True), (make_user("viewer", "part.view"), False)):
        client.force_login(user)
        assert ("DigiKey is turned off" in client.get(page).content.decode()) is seen


def test_no_distributor_is_asked_for_a_custom_part(admin, item, calls):
    item.custom_made = True
    assert services.get_prices(admin, item, ask="all") == []
    assert not calls
