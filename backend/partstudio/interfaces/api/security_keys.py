"""The security keys of the emergency administrator, the only account with a password."""

from datetime import datetime
from typing import Any

from django.http import HttpResponse
from ninja import Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.interfaces.api.auth import Request
from partstudio.platform.identity import security_keys

router = Router(tags=["Security keys"])


class SecurityKey(BaseModel):
    id: int
    name: str
    added_at: datetime
    last_used_at: datetime | None


def _key(key: Any) -> SecurityKey:
    return SecurityKey(
        id=key.pk, name=str(key), added_at=key.created_at, last_used_at=key.last_used_at
    )


@router.get("/session/security-keys", response=list[SecurityKey])
def list_security_keys(request: Request) -> list[SecurityKey]:
    """Those of the signed-in person. With at least one, the password alone is not enough."""
    return [_key(key) for key in security_keys.keys_of(request.user)]


class PasswordAgain(BaseModel):
    password: str


@router.post("/session/security-keys/options", response=dict[str, Any])
def begin_security_key(request: Request, data: PasswordAgain) -> dict[str, Any]:
    """For `PublicKeyCredential.parseCreationOptionsFromJSON` of the browser."""
    return security_keys.begin(request.user, data.password)


class NewSecurityKey(BaseModel):
    name: str = Field(max_length=100)
    credential: dict[str, Any]  # `toJSON()` of what the browser made from the options


@router.post("/session/security-keys", response={201: SecurityKey})
def add_security_key(request: Request, data: NewSecurityKey) -> SecurityKey:
    return _key(security_keys.add(request.user, data.name, data.credential))


@router.post("/session/security-keys/{int:key_id}/remove", response={204: None})
def remove_security_key(request: Request, key_id: int, data: PasswordAgain) -> HttpResponse:
    key = get(security_keys.keys_of(request.user), pk=key_id)
    security_keys.remove(request.user, key, data.password)
    return HttpResponse(status=204)
