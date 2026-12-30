"""The signed-in person: what they may do, and their picture."""

from django.conf import settings
from django.http import HttpResponse
from django.middleware.csrf import get_token
from ninja import File, Form, Router, UploadedFile
from pydantic import BaseModel, Field

from partstudio.domain.pricing.rates import company_currency
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person
from partstudio.interfaces.api.files import content_of
from partstudio.platform.identity import pictures
from partstudio.platform.identity.privileges import Privilege, area_of

router = Router(tags=["Session"])


class Session(BaseModel):
    person: PersonRef
    username: str  # password managers need it wherever a password is asked for
    email: str
    emergency: bool  # the administrator account that works without the sign-in provider
    roles: list[str]
    privileges: list[Privilege]
    ai_clients: bool  # people can connect one
    currency: str  # of all calculated costs, and the first choice for a new offer
    commit: str  # of PartStudio that runs, for a report about it. Empty if it is not known.


@router.get("/session", response=Session)
def get_session(request: Request) -> Session:
    """Everything the app needs to know about the person before it shows a page."""
    get_token(request)  # sets the cookie that the app has to send back with every change
    user = request.user
    roles = user.assignments.order_by("role__name").values_list("role__name", flat=True)
    return Session(
        person=person(user),
        username=user.username,
        email=user.email,
        emergency=user.is_superuser,
        roles=list(dict.fromkeys(roles)),
        privileges=[privilege for privilege in Privilege if user.may(privilege)],
        ai_clients=settings.MCP_ENABLED,
        currency=company_currency(),
        commit=settings.COMMIT,
    )


class PictureCut(BaseModel):
    """The square part to show: its middle as a share of width and height, and how large."""

    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    zoom: float = Field(1, ge=1, le=4)


@router.post("/session/picture", response=PersonRef)
def set_own_picture(
    request: Request, picture: File[UploadedFile], cut: Form[PictureCut]
) -> PersonRef:
    center = (cut.x, cut.y)
    return person(
        pictures.set_picture(request.user, content_of(picture), center=center, zoom=cut.zoom)
    )


@router.delete("/session/picture", response={204: None})
def remove_own_picture(request: Request) -> HttpResponse:
    pictures.remove_picture(request.user, request.user)
    return HttpResponse(status=204)


class PrivilegeInfo(BaseModel):
    code: Privilege
    label: str
    area: str


@router.get("/privileges", response=list[PrivilegeInfo])
def list_privileges(request: Request) -> list[PrivilegeInfo]:
    """All privileges there are, for the pages about roles and the account."""
    return [
        PrivilegeInfo(code=privilege, label=str(privilege.label), area=area_of(privilege))
        for privilege in Privilege
    ]
