import pytest

from partstudio.core.errors import Conflict, Denied, Invalid, NeedsConfirmation
from partstudio.domain.manufacturers.makers import (
    find_manufacturer,
    merge_manufacturers,
    similar_manufacturers,
    update_manufacturer,
)
from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerPart
from partstudio.domain.manufacturers.mpns import MpnDetails, create_mpn
from partstudio.domain.manufacturers.names import looks_alike, maker_key
from partstudio.domain.parts.queries import events_of_mpn
from partstudio.platform.audit.models import AuditEvent
from tests import world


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


def test_a_new_manufacturer_needs_confirmation(ada):
    with pytest.raises(NeedsConfirmation, match="new manufacturer"):
        create_mpn(ada, MpnDetails("Vishay", "CRCW0603"))
    assert not Manufacturer.objects.exists()
    world.new_mpn(ada, "CRCW0603", "Vishay")
    create_mpn(ada, MpnDetails(" VISHAY ", "OTHER-1"))
    assert Manufacturer.objects.count() == 1


def test_company_forms_do_not_create_a_second_manufacturer(ada):
    first = world.new_mpn(ada, "RC0402", "Yageo")
    second = create_mpn(ada, MpnDetails("YAGEO CORPORATION", "RC0603"))
    assert second.manufacturer == first.manufacturer


def test_the_doubt_names_the_known_manufacturer(ada):
    known = world.new_mpn(ada, "CRCW0402", "Vishay").manufacturer
    with pytest.raises(NeedsConfirmation, match=r"It looks like Vishay\.") as error:
        create_mpn(ada, MpnDetails("Vishay Dale", "X-1"))
    assert error.value.details == {"manufacturers": [{"id": str(known.pk), "name": "Vishay"}]}
    assert similar_manufacturers("Vishay Dale") == [known]
    assert similar_manufacturers("Vishay", besides=known) == []


def test_other_spellings_find_the_manufacturer(ada):
    maker = world.new_mpn(ada, "LM358", "Texas Instruments").manufacturer
    update_manufacturer(ada, maker, name="TI", add="National", reason="New name")
    for name in ("Texas-Instruments", "ti", "NATIONAL"):
        assert find_manufacturer(name) == maker
    other = world.new_mpn(ada, "NCP1117", "Onsemi").manufacturer
    with pytest.raises(Conflict, match="already means TI"):
        update_manufacturer(ada, other, name="Onsemi", add="National", reason="x")


def test_spellings_can_be_removed_but_not_the_name(ada):
    maker = world.new_mpn(ada, "LM358", "Texas Instruments").manufacturer
    update_manufacturer(ada, maker, name=maker.name, add="Tl", reason="x")
    ids = {entry.name: entry.pk for entry in maker.names.all()}
    with pytest.raises(Conflict, match="cannot be removed"):
        update_manufacturer(ada, maker, name=maker.name, remove=ids[maker.name], reason="x")
    update_manufacturer(ada, maker, name=maker.name, remove=ids["Tl"], reason="Typing mistake")
    assert [entry.name for entry in maker.names.all()] == [maker.name]


def test_changing_a_name_needs_a_reason(ada):
    maker = world.new_mpn(ada).manufacturer
    with pytest.raises(Invalid, match="why"):
        update_manufacturer(ada, maker, name="V", reason="")


def test_merge(ben, ada):
    keep = world.new_mpn(ada, "CRCW0402", "Vishay").manufacturer
    other = world.approved_mpn(ada, ben, "WSL2512", "Vishay Dale").manufacturer
    with pytest.raises(Invalid):
        merge_manufacturers(ben, keep, other, reason=" ")
    merge_manufacturers(ben, keep, other, reason="Same company")
    assert Manufacturer.objects.get() == keep
    assert keep.parts.count() == 2 and find_manufacturer("Vishay Dale") == keep
    event = AuditEvent.objects.get(action="manufacturer.merged")
    assert event.after["merged"] == "Vishay Dale: WSL2512" and event.reason == "Same company"
    assert event in events_of_mpn(ManufacturerPart.objects.get(mpn="WSL2512"))


def test_merge_is_refused(ada, ben):
    keep, other = (
        world.new_mpn(ada, "LM358", name).manufacturer for name in ("TI", "Texas Instruments")
    )
    with pytest.raises(Conflict, match="Both have the MPN LM358"):
        merge_manufacturers(ben, keep, other, reason="x")
    with pytest.raises(Invalid, match="another"):
        merge_manufacturers(ben, keep, keep, reason="x")
    with pytest.raises(Denied):
        merge_manufacturers(ada, keep, other, reason="x")
