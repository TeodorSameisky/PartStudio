"""Connecting KiCad: the computers of people, the package, and the copy in a Git repository.

What KiCad itself asks for is in `interfaces/eda/kicad`.
"""

from datetime import datetime
from uuid import UUID

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from ninja import Router, Status
from pydantic import BaseModel

from partstudio.core.models import get
from partstudio.domain.cad.catalogue import offered
from partstudio.domain.cad.packages import latest_package
from partstudio.domain.cad.revisions import GIT, PACKAGE
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person
from partstudio.interfaces.api.jobs import JobInfo, describe_jobs
from partstudio.platform.connections.models import Connection, ToolKey
from partstudio.platform.connections.rules import LIBRARY, kicad_panels
from partstudio.platform.connections.tool_keys import create_key, remove_key
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.jobs.schedule import worker_is_running

router = Router(tags=["KiCad"])


class Computer(BaseModel):
    id: UUID
    name: str
    person: PersonRef
    created_at: datetime
    last_used_at: datetime | None
    program: str  # that used it last, with its version


def _computer(key: ToolKey) -> Computer:
    return Computer(
        id=key.pk,
        name=key.name,
        person=person(key.user),
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        program=key.program,
    )


class PanelSignIn(BaseModel):
    """Somebody who uses KiCad's panel “Remote Symbols”, on any number of computers."""

    id: UUID  # as of AI clients, which are disconnected in the same way
    person: PersonRef
    created_at: datetime
    last_used_at: datetime | None


def _panel(connection: Connection) -> PanelSignIn:
    return PanelSignIn(
        id=connection.pk,
        person=person(connection.user),
        created_at=connection.created_at,
        last_used_at=connection.last_used_at,
    )


class KicadPackage(BaseModel):
    """Symbols and footprints, as the package manager of KiCad installs them."""

    version: str
    made_at: datetime
    symbols: int
    footprints: int
    size: int


def _package() -> KicadPackage | None:
    package = latest_package()
    return KicadPackage.model_validate(package, from_attributes=True) if package else None


class KicadAccess(BaseModel):
    version: int  # the oldest KiCad that can read the files
    parts: int  # that KiCad offers
    package: KicadPackage | None
    sign_in_days: int  # KiCad gets nothing more if its person did not sign in for so long
    computers: list[Computer]
    address: str  # of PartStudio, for the panel
    panel: PanelSignIn | None


@router.get("/kicad", response=KicadAccess)
def get_kicad(request: Request) -> KicadAccess:
    """What KiCad gets, and the computers of the signed-in person."""
    for privilege in LIBRARY:
        require(request.user, privilege)
    computers = ToolKey.objects.filter(user=request.user).select_related("user")
    panel = kicad_panels().filter(user=request.user).select_related("user").first()
    return KicadAccess(
        version=settings.KICAD_VERSION,
        parts=offered().count(),
        package=_package(),
        sign_in_days=settings.KICAD_SIGN_IN_DAYS,
        computers=[_computer(key) for key in computers],
        address=settings.BASE_URL,
        panel=_panel(panel) if panel else None,
    )


class ComputerInput(BaseModel):
    name: str


class NewComputer(BaseModel):
    """Both addresses contain the key. PartStudio cannot show them again later."""

    computer: Computer
    settings_file: str  # for the list of symbol libraries
    repository: str  # for the Plugin and Content Manager


@router.post("/kicad/computers", response={201: NewComputer})
def connect_computer(request: Request, data: ComputerInput) -> Status[NewComputer]:
    created, key = create_key(request.user, data.name)

    def address(name: str) -> str:
        return settings.BASE_URL + reverse(name, kwargs={"key": key})

    connected = NewComputer(
        computer=_computer(created),
        settings_file=address("kicad-settings"),
        repository=address("kicad-repository"),
    )
    return Status(201, connected)


@router.delete("/kicad/computers/{uuid:computer_id}", response={204: None})
def disconnect_computer(request: Request, computer_id: UUID) -> HttpResponse:
    """Works at once. Administrators can also disconnect the computers of others."""
    keys = ToolKey.objects.all()
    if not request.user.may(Privilege.USER_MANAGE):
        keys = keys.filter(user=request.user)
    remove_key(request.user, get(keys, pk=computer_id))
    return HttpResponse(status=204)


class GitRepository(BaseModel):
    address: str
    branch: str


class KicadAdministration(BaseModel):
    package: KicadPackage | None
    git: GitRepository | None  # nothing if no repository is set up
    worker_running: bool
    jobs: list[JobInfo]  # that build the package and write into the repository
    computers: list[Computer]
    panels: list[PanelSignIn]


@router.get("/kicad/administration", response=KicadAdministration)
def get_kicad_administration(request: Request) -> KicadAdministration:
    """Is everything published, and who uses it?"""
    require(request.user, Privilege.USER_MANAGE)
    address = settings.KICAD_GIT_URL
    computers = ToolKey.objects.select_related("user").order_by("user__username", "name")
    panels = kicad_panels().select_related("user").order_by("user__username")
    return KicadAdministration(
        package=_package(),
        git=GitRepository(address=address, branch=settings.KICAD_GIT_BRANCH) if address else None,
        worker_running=worker_is_running(),
        jobs=describe_jobs([PACKAGE, GIT] if address else [PACKAGE]),
        computers=[_computer(key) for key in computers],
        panels=[_panel(connection) for connection in panels],
    )
