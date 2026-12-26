"""The invented library is the first thing somebody sees who tries PartStudio out."""

import pytest
from django.core.management import CommandError, call_command

from partstudio.domain.cad.models import CadRevision, ItemKind, LibraryItem
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.parts.models import Organisation, Part, PartRevision
from partstudio.domain.pricing.models import Offer
from partstudio.domain.products.models import PcbRevision, Product
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import EntryImage
from tests.interfaces.api.client import Api

pytestmark = pytest.mark.django_db


def states(model: type) -> set[str]:
    return set(model._default_manager.values_list("state", flat=True))  # type: ignore[attr-defined]


def test_shows_something_of_everything(client) -> None:
    call_command("load_example", password="only-for-this-test")
    for name in ("admin", "ada", "ben", "chris", "dana"):
        assert client.login(username=name, password="only-for-this-test")

    assert {"draft", "in_review", "approved"} <= states(ManufacturerPart) & states(PartRevision)
    assert {"in_review", "approved"} <= states(PcbRevision) & states(CadRevision)
    assert set(LibraryItem.objects.values_list("kind", flat=True)) == set(ItemKind.values)
    assert Part.objects.filter(do_not_use=True, replaced_by__isnull=False).exists()
    assert set(Product.objects.values_list("lifecycle", flat=True)) >= {"active", "discontinued"}
    assert Offer.objects.exclude(file_name="").exists()
    assert EntryImage.objects.exists()

    ben = Api(User.objects.get(username="ben"))
    waiting = ben.get("/reviews")["waiting"]
    kinds = {"mpn", "part_revision", "pcb_revision", "cad_revision"}
    assert {one["kind"] for one in waiting} >= kinds
    chris = User.objects.get(username="chris")
    assert chris.may(Privilege.IMPORT_RUN) and not chris.may(Privilege.CATEGORY_MANAGE)
    issued, typed = Organisation.objects.order_by("name")
    assert issued.pattern and typed.takes_existing
    assert {"1102-001", "R0603-49K9-1"} <= set(Part.objects.values_list("kpn", flat=True))


def test_never_mixes_with_a_real_library(resistors) -> None:
    before = User.objects.count()
    with pytest.raises(CommandError, match="already something"):
        call_command("load_example", password="only-for-this-test")
    assert User.objects.count() == before
