import importlib

import pytest
from django.apps import apps
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from audit.models import AuditEvent
from prices.models import CachedPrice, Provider
from prices.providers import CONNECTIONS
from sources import services
from sources.models import Manufacturer, ManufacturerName, ManufacturerPart
from sources.names import looks_alike, maker_key


@pytest.fixture
def ada(make_user):
    return make_user("ada", "part.view", "source.draft", "source.approve")


def mpn(actor, number, manufacturer):
    return services.create_mpn(actor, manufacturer=manufacturer, mpn=number, confirmed=True)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Yageo", "YAGEO Corporation"),
        ("Würth Elektronik", "Wurth Elektronik GmbH & Co. KG"),
        ("STMicroelectronics", "STMicroelectronics N.V."),
        ("Murata Manufacturing", "Murata Manufacturing Co., Ltd."),
        ("Texas Instruments", "Texas-Instruments, Inc"),
    ],
)
def test_the_same_company(one, other):
    assert maker_key(one) == maker_key(other)


@pytest.mark.parametrize(
    ("one", "other", "alike"),
    [
        ("Vishay", "Vishay Dale", True),
        ("TI", "Texas Instruments Inc.", True),
        ("Panasonic", "Pansonic", True),
        ("Würth", "Wuerth", True),
        ("Taiwan Semiconductor", "Taiwan Yuden", False),
        ("onsemi", "Nexperia", False),
        ("ABB", "ABC", False),
        ("AG", "?", False),
    ],
)
def test_similar_companies(one, other, alike):
    assert maker_key(one) != maker_key(other)
    assert looks_alike(one, other) is looks_alike(other, one) is alike


def test_company_forms_do_not_create_a_second_manufacturer(ada):
    first = mpn(ada, "RC0402", "Yageo")
    second = services.create_mpn(ada, manufacturer="YAGEO CORPORATION", mpn="RC0603")
    assert second.manufacturer == first.manufacturer


def test_the_form_offers_the_known_manufacturer(client, ada):
    mpn(ada, "CRCW0402", "Vishay")
    client.force_login(ada)
    url, data = reverse("mpn_new"), {"manufacturer": "Vishay Dale", "mpn": "X-1", "rohs": "unknown"}
    shown = client.post(url, data).content.decode()
    assert "It looks like Vishay." in shown and 'value="use:Vishay"' in shown
    client.post(url, {**data, "confirm": "use:Vishay"})
    assert ManufacturerPart.objects.get(mpn="X-1").manufacturer.name == "Vishay"
    client.post(url, {**data, "mpn": "Y-1", "confirm": "on"})
    assert ManufacturerPart.objects.get(mpn="Y-1").manufacturer.name == "Vishay Dale"


def test_merge(client, ada, make_user):
    keep = mpn(ada, "CRCW0402", "Vishay").manufacturer
    other = mpn(ada, "WSL2512", "Vishay Dale").manufacturer
    client.force_login(ada)
    assert "Looks like Vishay Dale" in client.get(reverse("manufacturer_list")).content.decode()
    url = reverse("manufacturer_edit", args=[keep.pk])
    data = {"task": "merge", "merge-other": other.pk, "merge-reason": "Same company"}
    assert client.post(url, {**data, "merge-reason": ""}).status_code == 200
    assert Manufacturer.objects.count() == 2
    assert client.post(url, data).status_code == 302
    assert Manufacturer.objects.get() == keep
    assert keep.parts.count() == 2 and services.find_manufacturer("Vishay Dale") == keep
    event = AuditEvent.objects.get(action="manufacturer.merged")
    assert event.after["merged"] == "Vishay Dale: WSL2512" and event.reason == "Same company"
    page = client.get(reverse("mpn_history", args=[ManufacturerPart.objects.first().pk]))
    assert "Manufacturers merged" in page.content.decode()


def test_merge_is_refused(ada, make_user):
    keep, other = (mpn(ada, "LM358", name).manufacturer for name in ("TI", "Texas Instruments"))
    with pytest.raises(ValidationError, match="Both have the MPN LM358"):
        services.merge_manufacturers(ada, keep, other, reason="x")
    with pytest.raises(ValidationError, match="another"):
        services.merge_manufacturers(ada, keep, keep, reason="x")
    drafter = make_user("eve", "part.view", "source.draft")
    with pytest.raises(PermissionDenied):
        services.merge_manufacturers(drafter, keep, other, reason="x")


def test_spellings_can_be_removed_but_not_the_name(client, ada):
    maker = mpn(ada, "LM358", "Texas Instruments").manufacturer
    services.update_manufacturer(ada, maker, name=maker.name, other_name="Tl", reason="x")
    client.force_login(ada)
    url = reverse("manufacturer_edit", args=[maker.pk])
    data = {"name": maker.name, "reason": "Typing mistake"}
    client.post(url, {**data, "remove": maker.name})
    client.post(url, {**data, "remove": "Tl"})
    assert [entry.name for entry in maker.names.all()] == [maker.name]


def test_a_distributors_name_can_become_a_spelling(client, ada, monkeypatch):
    item = mpn(ada, "LM358", "Texas Instruments")
    offer = {"sku": "1", "url": "", "stock": 1, "currency": "EUR", "breaks": [[1, "1"]]}
    monkeypatch.setitem(CONNECTIONS, "digikey", lambda wanted: [{**offer, "maker": "Burr Brown"}])
    Provider.objects.filter(code="digikey").update(enabled=True)
    client.force_login(ada)
    shown = client.get(reverse("mpn_prices", args=[item.pk])).content.decode()
    assert "Made by Burr Brown" in shown and "Same as Texas Instruments" in shown
    client.post(reverse("manufacturer_same", args=[item.pk]), {"name": "Burr Brown"})
    assert services.find_manufacturer("burr-brown") == item.manufacturer
    assert not CachedPrice.objects.exists()  # the next answer uses the new spelling


def test_stored_names_get_their_new_key(ada):
    for name in ("Yageo Corporation", "Vishay", "Vishay Inc."):
        maker = Manufacturer.objects.create(name=name)
        old = "".join(c for c in name.casefold() if c.isalnum())
        ManufacturerName.objects.create(manufacturer=maker, name=name, key=old)
    importlib.import_module("sources.migrations.0006_manufacturer_keys").renew(apps, None)
    keys = dict(ManufacturerName.objects.values_list("name", "key"))
    assert keys == {"Yageo Corporation": "yageo", "Vishay": "vishay", "Vishay Inc.": "vishayinc"}
    keep, other = (
        Manufacturer.objects.get(name="Vishay"),
        Manufacturer.objects.get(name="Vishay Inc."),
    )
    assert services.similar_manufacturers("Vishay", besides=keep) == [other]
    services.merge_manufacturers(ada, keep, other, reason="x")
