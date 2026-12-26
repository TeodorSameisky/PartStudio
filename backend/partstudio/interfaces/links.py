"""The addresses of the app's pages, for everything that points to one.

The app itself defines them in frontend/src/app/routes.tsx. A test compares both.

The address of a part is a promise: it is stored in EDA libraries and schematics, where it has
to work for years. Neither /parts/ nor the way a number is written behind it may ever change.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from django.db import models

from partstudio.domain.cad.models import CadRevision
from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerPart
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    NumberReservation,
    Organisation,
    Parameter,
    Part,
    PartRevision,
)
from partstudio.domain.pricing.models import CostSettings, Offer, Provider, Purchase
from partstudio.domain.products.models import Pcb, PcbRevision, Product
from partstudio.platform.identity.models import Role, User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import Reviewable


def in_address(kpn: str) -> str:
    """Write a part number as one piece of a path: 10k/1% becomes 10k~2F1~25.

    Letters, digits and - . _ stay, all other bytes become ~ and two hexadecimal digits. The
    usual % does not work here, because web servers on the way read or refuse %2F and %25.
    """
    return quote(kpn, safe="").replace("~", "%7E").replace("%", "~")


def from_address(text: str) -> str:
    """The part number in such a path, also if someone wrote it there as it is."""
    return re.sub(
        "(?:~[0-9A-Fa-f]{2})+",
        lambda found: bytes.fromhex(found[0].replace("~", "")).decode(errors="replace"),
        text,
    )


def part(kpn: object) -> str:
    return f"/parts/{in_address(str(kpn))}"


def mpn(pk: object) -> str:
    return f"/mpns/{pk}"


def manufacturer(pk: object) -> str:
    return f"/manufacturers/{pk}"


def category(code: object) -> str:
    return f"/admin/categories/{code}"


def organisation(pk: object) -> str:
    return f"/admin/organisations/{pk}"


def library_item(pk: object) -> str:
    return f"/library/{pk}"


def product(pk: object) -> str:
    return f"/products/{pk}"


def pcb(pk: object) -> str:
    return f"/pcbs/{pk}"


def pcb_revision(pk: object) -> str:
    return f"/pcb-revisions/{pk}"


def pcb_cost(pk: object) -> str:
    return f"/pcb-revisions/{pk}/cost"


def offer(pk: object) -> str:
    return f"/offers/{pk}"


def person(pk: object) -> str:
    return f"/admin/people/{pk}"


def role(pk: object) -> str:
    return f"/admin/roles/{pk}"


def review(kind: str, pk: object) -> str:
    return f"/reviews/{kind}/{pk}"


REVIEWS = "/reviews"
LIBRARY = "/library"
AI_CLIENTS = "/account/ai-clients"

# In the search, by the name of the area.
AREAS: dict[str, Callable[[object], str]] = {
    "parts": part,
    "mpns": mpn,
    "library": library_item,
    "products": product,
    "pcbs": pcb,
}


# --- Links for the audit log -----------------------------------------------


@dataclass(frozen=True)
class _Place:
    """The page about one type of item in the audit log."""

    model: type[models.Model]
    key: str  # the field that the address needs
    page: Callable[[object], str]
    privilege: Privilege
    only: dict[str, Any] = field(default_factory=dict)


_PLACES = {
    "part": _Place(Part, "kpn", part, Privilege.PART_VIEW),
    "part_revision": _Place(PartRevision, "part__kpn", part, Privilege.PART_VIEW),
    "mpn_use": _Place(MpnUse, "part__kpn", part, Privilege.PART_VIEW),
    "mpn": _Place(ManufacturerPart, "pk", mpn, Privilege.PART_VIEW),
    "manufacturer": _Place(Manufacturer, "pk", manufacturer, Privilege.PART_VIEW),
    "cad_revision": _Place(
        CadRevision, "pk", lambda pk: review(CadRevision.AUDIT_TYPE, pk), Privilege.PART_VIEW
    ),
    "category": _Place(Category, "code", category, Privilege.CATEGORY_MANAGE),
    "parameter": _Place(Parameter, "category__code", category, Privilege.CATEGORY_MANAGE),
    "organisation": _Place(Organisation, "pk", organisation, Privilege.KPN_MANAGE),
    "reservation": _Place(NumberReservation, "organisation", organisation, Privilege.KPN_MANAGE),
    "product": _Place(Product, "pk", product, Privilege.PRODUCT_VIEW),
    "pcb": _Place(Pcb, "pk", pcb, Privilege.PRODUCT_VIEW),
    "pcb_revision": _Place(PcbRevision, "pk", pcb_revision, Privilege.PRODUCT_VIEW),
    "offer": _Place(Offer, "pk", offer, Privilege.COST_VIEW, {"removed_at": None}),
    "purchase": _Place(Purchase, "revision", pcb_cost, Privilege.COST_VIEW),
    "cost_settings": _Place(
        CostSettings, "pk", lambda _: "/admin/currency", Privilege.PRICE_MANAGE
    ),
    "price_provider": _Place(
        Provider, "pk", lambda _: "/admin/price-providers", Privilege.PRICE_MANAGE
    ),
    "user": _Place(User, "pk", person, Privilege.USER_MANAGE),
    "role": _Place(Role, "pk", role, Privilege.USER_MANAGE),
}


def for_items(user: User, items: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """Pages of these items (type, ID) that still exist and that the person may open."""
    ids: dict[str, set[str]] = {}
    for kind, pk in items:
        ids.setdefault(kind, set()).add(pk)
    found = {}
    for kind, wanted in ids.items():
        place = _PLACES.get(kind)
        if place is None or not user.may(place.privilege):
            continue
        rows = place.model._default_manager.filter(pk__in=wanted, **place.only)
        for pk, key in rows.order_by().values_list("pk", place.key):
            found[kind, str(pk)] = place.page(key)
    return found


def of_subject(subject: Reviewable) -> str:
    """The page of an item that is reviewed."""
    match subject:
        case PartRevision() | MpnUse():
            return part(subject.part.kpn)
        case CadRevision():
            return part(subject.part.kpn) if subject.part else LIBRARY
        case ManufacturerPart():
            return mpn(subject.pk)
        case PcbRevision():
            return pcb_revision(subject.pk)
    raise NotImplementedError(type(subject))
