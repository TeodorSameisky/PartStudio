"""Manufacturers and the spellings of their names."""

from collections.abc import Sequence
from uuid import UUID

from django.db.models import Count
from ninja import Query, Router
from pydantic import BaseModel

from partstudio.core.models import get
from partstudio.domain.manufacturers import makers
from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerName
from partstudio.domain.manufacturers.names import looks_alike, maker_key
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import Reason
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Manufacturers"])

SUGGESTIONS = 50


class ManufacturerRow(BaseModel):
    id: UUID
    name: str
    spellings: list[str]
    mpns: int
    similar: list[NamedRef]  # probably the same company


class ManufacturerQuery(PageQuery):
    q: str = ""


def _ref(maker: Manufacturer) -> NamedRef:
    return NamedRef(id=maker.pk, name=maker.name)


def _rows(page: Sequence[Manufacturer]) -> list[ManufacturerRow]:
    names = list(ManufacturerName.objects.select_related("manufacturer"))
    counted = Manufacturer.objects.filter(pk__in=[maker.pk for maker in page]).order_by()
    sizes = dict(counted.annotate(size=Count("parts")).values_list("pk", "size"))
    rows = []
    for maker in page:
        own = [name.name for name in names if name.manufacturer_id == maker.pk]
        similar = {
            name.manufacturer
            for name in names
            if name.manufacturer_id != maker.pk and any(looks_alike(name.name, one) for one in own)
        }
        rows.append(
            ManufacturerRow(
                id=maker.pk,
                name=maker.name,
                spellings=own,
                mpns=sizes[maker.pk],
                similar=[_ref(one) for one in sorted(similar, key=lambda one: one.name)],
            )
        )
    return rows


@router.get("/manufacturers", response=Page[ManufacturerRow])
def list_manufacturers(request: Request, query: Query[ManufacturerQuery]) -> Page[ManufacturerRow]:
    require(request.user, Privilege.PART_VIEW)
    found = Manufacturer.objects.all()
    if query.q.strip():
        names = ManufacturerName.objects.filter(name__icontains=query.q.strip())
        found = found.filter(pk__in=names.values("manufacturer"))
    return page_of_rows(found, query, _rows)


@router.get("/manufacturer-suggestions", response=list[NamedRef])
def suggest_manufacturers(request: Request, q: str = "") -> list[NamedRef]:
    """Known manufacturers whose name, in any spelling, contains what was typed."""
    require(request.user, Privilege.PART_VIEW)
    found = Manufacturer.objects.all()
    if q.strip():
        key = maker_key(q)
        if not key:
            return []
        names = ManufacturerName.objects.filter(key__contains=key)
        found = found.filter(pk__in=names.values("manufacturer"))
    return [_ref(maker) for maker in found[:SUGGESTIONS]]


class Spelling(BaseModel):
    id: UUID
    name: str
    is_name: bool  # means the same as the name of the manufacturer, so it has to stay


class ManufacturerDetail(BaseModel):
    id: UUID
    name: str
    spellings: list[Spelling]
    mpns: int
    similar: list[NamedRef]


def _detail(maker: Manufacturer) -> ManufacturerDetail:
    return ManufacturerDetail(
        id=maker.pk,
        name=maker.name,
        spellings=[
            Spelling(id=one.pk, name=one.name, is_name=one.key == maker_key(maker.name))
            for one in maker.names.all()
        ],
        mpns=maker.parts.count(),
        similar=[_ref(one) for one in makers.similar_manufacturers(maker.name, besides=maker)],
    )


@router.get("/manufacturers/{uuid:manufacturer_id}", response=ManufacturerDetail)
def get_manufacturer(request: Request, manufacturer_id: UUID) -> ManufacturerDetail:
    require(request.user, Privilege.PART_VIEW)
    return _detail(get(Manufacturer, pk=manufacturer_id))


class ManufacturerChange(Reason):
    name: str
    add: str = ""  # another spelling
    remove: UUID | None = None  # the ID of a spelling


@router.put("/manufacturers/{uuid:manufacturer_id}", response=ManufacturerDetail)
def update_manufacturer(
    request: Request, manufacturer_id: UUID, data: ManufacturerChange
) -> ManufacturerDetail:
    maker = get(Manufacturer, pk=manufacturer_id)
    return _detail(makers.update_manufacturer(request.user, maker, **dict(data)))


class ManufacturerMerge(Reason):
    other: UUID  # it disappears


@router.post("/manufacturers/{uuid:manufacturer_id}/merge", response=ManufacturerDetail)
def merge_manufacturers(
    request: Request, manufacturer_id: UUID, data: ManufacturerMerge
) -> ManufacturerDetail:
    """Move the MPNs and spellings of the other one here. This cannot be undone."""
    maker, other = get(Manufacturer, pk=manufacturer_id), get(Manufacturer, pk=data.other)
    return _detail(makers.merge_manufacturers(request.user, maker, other, reason=data.reason))
