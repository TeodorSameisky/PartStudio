"""Schemas that several answers share, and the functions that fill them.

An answer is a plain pydantic model that a function fills field by field, so the type checker
finds a missing or wrong one. Answers have no default values: every field is always there.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from partstudio.core.text import plain
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.products.models import Lifecycle, PcbRevision, Product
from partstudio.domain.products.usage import Need
from partstudio.platform.identity.models import User
from partstudio.platform.reviews.models import State


class PersonRef(BaseModel):
    id: UUID
    name: str
    picture: UUID | None  # a new picture has a new ID, so browsers can keep it


def person(user: User) -> PersonRef:
    return PersonRef(id=user.pk, name=str(user), picture=user.picture_id)


def person_or_none(user: User | None) -> PersonRef | None:
    return person(user) if user else None


class MpnRef(BaseModel):
    id: UUID
    mpn: str
    manufacturer: str


def mpn_ref(item: ManufacturerPart) -> MpnRef:
    return MpnRef(id=item.pk, mpn=item.mpn, manufacturer=item.manufacturer.name)


class MpnInfo(MpnRef):
    """What is worth knowing about an MPN beside a part."""

    description: str
    datasheet_url: str
    state: State
    status: MpnStatus
    last_buy_date: date | None
    rohs: Rohs
    custom_made: bool


def mpn_info(item: ManufacturerPart) -> MpnInfo:
    return MpnInfo(
        id=item.pk,
        mpn=item.mpn,
        manufacturer=item.manufacturer.name,
        description=item.description,
        datasheet_url=item.datasheet_url,
        state=State(item.state),
        status=MpnStatus(item.status),
        last_buy_date=item.last_buy_date,
        rohs=Rohs(item.rohs),
        custom_made=item.custom_made,
    )


class ProductRef(BaseModel):
    id: UUID
    name: str
    lifecycle: Lifecycle


def product_ref(product: Product) -> ProductRef:
    return ProductRef(id=product.pk, name=product.name, lifecycle=Lifecycle(product.lifecycle))


class PcbRevisionRef(BaseModel):
    id: UUID
    name: str
    state: State


def revision_ref(revision: PcbRevision) -> PcbRevisionRef:
    return PcbRevisionRef(id=revision.pk, name=revision.name, state=State(revision.state))


class BomPlace(BaseModel):
    """Where a BOM names a part. For a line without a number nothing else says what it is."""

    pcb: str
    revision: PcbRevisionRef
    references: str


def bom_places(need: Need) -> list[BomPlace]:
    return [
        BomPlace(
            pcb=place.revision.pcb.name,
            revision=revision_ref(place.revision),
            references=place.references,
        )
        for place in need.places
    ]


class Reason(BaseModel):
    """Why something is changed. The history keeps it."""

    reason: str = Field("", max_length=1000)


def money(amount: Decimal) -> str:
    """A calculated amount, without the many digits of a division."""
    return plain(amount.quantize(Decimal("0.00000001")))
