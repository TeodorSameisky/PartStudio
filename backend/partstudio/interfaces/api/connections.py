"""AI clients that people connected to PartStudio."""

from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from django.conf import settings
from django.http import HttpResponse
from ninja import Router
from pydantic import BaseModel

from partstudio.core.models import get
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person
from partstudio.platform.connections import rules
from partstudio.platform.connections.models import Connection
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["AI clients"])


class ClientChoice(BaseModel):
    """Something that people can let a client do."""

    code: Privilege
    label: str
    prepares: bool  # drafts and proposals; otherwise it only reads


def _choices(choices: Iterable[rules.Choice]) -> list[ClientChoice]:
    return [
        ClientChoice(code=one.privilege, label=one.name, prepares=one.prepares) for one in choices
    ]


class ConnectedClient(BaseModel):
    id: UUID
    name: str
    person: PersonRef
    created_at: datetime
    last_used_at: datetime | None
    privileges: list[Privilege]
    it_may: str  # the same in words


def _client(connection: Connection) -> ConnectedClient:
    granted = {one.privilege for one in connection.granted.all()}
    return ConnectedClient(
        id=connection.pk,
        name=connection.name,
        person=person(connection.user),
        created_at=connection.created_at,
        last_used_at=connection.last_used_at,
        privileges=[privilege for privilege in Privilege if privilege in granted],
        it_may=rules.in_words(granted),
    )


class OwnConnections(BaseModel):
    address: str  # what the client needs
    possible: list[ClientChoice]  # what this person can give a client
    sign_in_days: int  # a client pauses if its person did not sign in for so long
    clients: list[ConnectedClient]


@router.get("/connections", response=OwnConnections)
def list_connections(request: Request) -> OwnConnections:
    """The clients of the signed-in person."""
    own = rules.ai_clients().filter(user=request.user).select_related("user")
    return OwnConnections(
        address=settings.MCP_URL,
        possible=_choices(rules.grantable(request.user) if settings.MCP_ENABLED else ()),
        sign_in_days=settings.MCP_SIGN_IN_DAYS,
        clients=[_client(one) for one in own.prefetch_related("granted")],
    )


class ClientPrivileges(BaseModel):
    privileges: list[Privilege]


@router.put("/connections/{uuid:connection_id}", response=ConnectedClient)
def update_connection(
    request: Request, connection_id: UUID, data: ClientPrivileges
) -> ConnectedClient:
    """Change what an own client may do, without signing in again."""
    own = rules.ai_clients().filter(user=request.user).select_related("application")
    known = get(own, pk=connection_id)
    changed = rules.connect(request.user, known.application, known.name, data.privileges)
    return _client(changed)


@router.delete("/connections/{uuid:connection_id}", response={204: None})
def disconnect(request: Request, connection_id: UUID) -> HttpResponse:
    """Works at once, also for KiCad's panel. Administrators can disconnect those of others."""
    connections = Connection.objects.all()
    if not request.user.may(Privilege.USER_MANAGE):
        connections = connections.filter(user=request.user)
    rules.disconnect(request.user, get(connections, pk=connection_id))
    return HttpResponse(status=204)


class ClientRules(BaseModel):
    possible: list[ClientChoice]
    allowed: list[Privilege]
    clients: list[ConnectedClient]


def _rules() -> ClientRules:
    allowed = rules.allowed()
    every = rules.ai_clients().select_related("user").prefetch_related("granted")
    return ClientRules(
        possible=_choices(rules.POSSIBLE),
        allowed=[one.privilege for one in rules.POSSIBLE if one.privilege in allowed],
        clients=[_client(one) for one in every.order_by("name", "user__username")],
    )


@router.get("/ai-clients", response=ClientRules)
def get_client_rules(request: Request) -> ClientRules:
    """What clients may do at most, and all that are connected."""
    require(request.user, Privilege.USER_MANAGE)
    return _rules()


class AllowedPrivileges(BaseModel):
    allowed: list[Privilege]


@router.put("/ai-clients", response=ClientRules)
def set_client_rules(request: Request, data: AllowedPrivileges) -> ClientRules:
    """Applies to every connection at once."""
    rules.set_allowed(request.user, data.allowed)
    return _rules()
