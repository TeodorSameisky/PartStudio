"""Organisations, how they number their parts, and the numbers reserved for existing ones."""

from uuid import UUID

from django.http import HttpResponse
from ninja import Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.domain.parts import numbering
from partstudio.domain.parts.models import Category, NumberReservation, Organisation
from partstudio.domain.parts.queries import find_parts, number_of_parts
from partstudio.interfaces.api.auth import Request
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Organisations"])


class OrganisationInfo(BaseModel):
    """What lists, filters and forms need. One without both kinds of numbers is closed."""

    id: UUID
    name: str
    pattern: str  # how PartStudio writes new numbers, empty if it issues none
    takes_existing: bool  # numbers in any other form can be entered
    parts: int


class ReservedRange(BaseModel):
    id: UUID
    name: str  # 1102-001 to 1102-050
    category: str | None  # its code
    reason: str
    used: int
    closed: bool


class OrganisationDetail(OrganisationInfo):
    ranges: list[ReservedRange]


def _info(organisation: Organisation, parts: int) -> OrganisationInfo:
    return OrganisationInfo(
        id=organisation.pk,
        name=organisation.name,
        pattern=organisation.pattern,
        takes_existing=organisation.takes_existing,
        parts=parts,
    )


@router.get("/organisations", response=list[OrganisationInfo])
def list_organisations(request: Request) -> list[OrganisationInfo]:
    require(request.user, Privilege.PART_VIEW)
    # A sum leaves out the usual order.
    found = Organisation.objects.annotate(size=number_of_parts()).order_by("name")
    return [_info(one, one.size) for one in found]


def _detail(organisation: Organisation) -> OrganisationDetail:
    used = numbering.parts_in_ranges(organisation)
    return OrganisationDetail(
        **dict(_info(organisation, find_parts(organisation=organisation).count())),
        ranges=[
            ReservedRange(
                id=one.pk,
                name=str(one),
                category=one.category.code if one.category else None,
                reason=one.reason,
                used=used.get(one.pk, 0),
                closed=one.closed_at is not None,
            )
            for one in organisation.reservations.select_related("category")
        ],
    )


class OrganisationData(BaseModel):
    name: str
    pattern: str = ""
    takes_existing: bool = False


@router.post("/organisations", response={201: OrganisationDetail})
def create_organisation(request: Request, data: OrganisationData) -> OrganisationDetail:
    return _detail(numbering.save_organisation(request.user, **dict(data)))


@router.get("/organisations/{uuid:organisation_id}", response=OrganisationDetail)
def get_organisation(request: Request, organisation_id: UUID) -> OrganisationDetail:
    require(request.user, Privilege.KPN_MANAGE)
    return _detail(get(Organisation, pk=organisation_id))


@router.put("/organisations/{uuid:organisation_id}", response=OrganisationDetail)
def update_organisation(
    request: Request, organisation_id: UUID, data: OrganisationData
) -> OrganisationDetail:
    """Existing numbers stay as they are. A new pattern is for the parts that follow."""
    organisation = get(Organisation, pk=organisation_id)
    return _detail(numbering.save_organisation(request.user, organisation, **dict(data)))


class NumbersForNewPart(BaseModel):
    next_kpn: str  # empty if PartStudio issues none
    open_ranges: list[str]  # for parts that already have a number


@router.get("/organisations/{uuid:organisation_id}/numbers", response=NumbersForNewPart)
def get_numbers(request: Request, organisation_id: UUID, category: str = "") -> NumbersForNewPart:
    """What the form for a new part shows. The number is only issued when the part is created."""
    require(request.user, Privilege.PART_DRAFT)
    organisation, found = get(Organisation, pk=organisation_id), get(Category, code=category)
    ranges = numbering.ranges_of(organisation, found).filter(closed_at=None)
    return NumbersForNewPart(
        next_kpn=numbering.next_kpn(organisation, found),
        open_ranges=[str(one) for one in ranges.select_related("category")],
    )


# --- Reserved numbers ------------------------------------------------------


class NewRange(BaseModel):
    category: str = ""  # its code, needed if the numbers contain it
    first: int = Field(ge=1)
    last: int = Field(ge=1)
    reason: str


@router.post("/organisations/{uuid:organisation_id}/ranges", response={201: OrganisationDetail})
def reserve_range(request: Request, organisation_id: UUID, data: NewRange) -> OrganisationDetail:
    organisation = get(Organisation, pk=organisation_id)
    numbering.reserve_numbers(
        request.user,
        organisation,
        get(Category, code=data.category) if data.category else None,
        first=data.first,
        last=data.last,
        reason=data.reason,
    )
    return _detail(organisation)


def _range(pk: UUID) -> NumberReservation:
    return get(NumberReservation.objects.select_related("organisation"), pk=pk)


@router.post("/ranges/{uuid:range_id}/close", response=OrganisationDetail)
def close_range(request: Request, range_id: UUID) -> OrganisationDetail:
    """Its unused numbers stay blocked, but no more existing numbers can be entered."""
    found = _range(range_id)
    numbering.close_reservation(request.user, found)
    return _detail(found.organisation)


@router.delete("/ranges/{uuid:range_id}", response={204: None})
def delete_range(request: Request, range_id: UUID) -> HttpResponse:
    numbering.delete_reservation(request.user, _range(range_id))
    return HttpResponse(status=204)
