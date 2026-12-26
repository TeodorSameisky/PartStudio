"""Which person a token stands for, and what this call may see.

AI clients and KiCad sign in at the same server. A token is only good for one of the two.
"""

import hashlib
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone
from oauth2_provider.models import AccessToken
from oauth2_provider.oauth2_validators import OAuth2Validator
from oauth2_provider.scopes import SettingsScopes

from partstudio.platform.connections.models import Connection
from partstudio.platform.connections.rules import allowed, is_kicad
from partstudio.platform.identity.models import User


def signed_in_lately(user: User, days: int) -> bool:
    """Someone disabled at the sign-in provider can no longer sign in, so their programs stop."""
    limit = timezone.now() - timedelta(days=days)
    return user.is_active and user.last_login is not None and user.last_login > limit


class Scopes(SettingsScopes):
    """KiCad can only ask for the library, and all others only for what AI clients may get."""

    def get_available_scopes(
        self, application: Any = None, request: Any = None, *args: Any, **kwargs: Any
    ) -> list[str]:
        if application and is_kicad(application):
            return [settings.KICAD_SCOPE]
        return [settings.MCP_SCOPE] if settings.MCP_ENABLED else []

    def get_default_scopes(
        self, application: Any = None, request: Any = None, *args: Any, **kwargs: Any
    ) -> list[str]:
        return self.get_available_scopes(application)


class Validator(OAuth2Validator):
    def validate_refresh_token(
        self, refresh_token: Any, client: Any, request: Any, *args: Any, **kwargs: Any
    ) -> bool:
        # Refused here too, so the client opens the sign-in instead of trying again.
        fine = super().validate_refresh_token(refresh_token, client, request, *args, **kwargs)
        days = settings.KICAD_SIGN_IN_DAYS if is_kicad(client) else settings.MCP_SIGN_IN_DAYS
        return bool(fine) and signed_in_lately(request.user, days)


def valid_token(text: str, scope: str, resource: str) -> AccessToken | None:
    checksum = hashlib.sha256(text.encode()).hexdigest()
    token = AccessToken.objects.select_related("user").filter(token_checksum=checksum).first()
    if (
        token is None
        or token.user is None
        or not token.is_valid([scope])
        or token.resource != [resource]  # issued for this purpose only
    ):
        return None
    return token


def use_connection(user: User, application_id: Any) -> Connection | None:
    """The connection to which a token belongs. Its last use is shown to the person."""
    connection = Connection.objects.filter(user=user, application=application_id).first()
    if connection:
        now, last = timezone.now(), connection.last_used_at
        if last is None or now - last > timedelta(minutes=1):
            Connection.objects.filter(pk=connection.pk).update(last_used_at=now)
    return connection


@dataclass(frozen=True)
class Caller:
    """An AI client that works for a person."""

    user: User  # limited to what the client may do for them
    client: str  # its name, which is kept with everything that it writes


def caller_of(authorization: str) -> Caller | None:
    """Who asks, from an Authorization header.

    Everything is read again on every call, so a removed role, a disabled account, a changed
    policy and a disconnected client take effect at once.
    """
    scheme, _, text = authorization.partition(" ")
    if scheme.lower() != "bearer" or not text.strip():
        return None
    token = valid_token(text.strip(), settings.MCP_SCOPE, settings.MCP_URL)
    if token is None or not signed_in_lately(token.user, settings.MCP_SIGN_IN_DAYS):
        return None
    connection = use_connection(token.user, token.application_id)
    if connection is None or token.created < connection.created_at:
        return None
    granted = connection.granted.values_list("privilege", flat=True)
    return Caller(token.user.limited_to(frozenset(granted) & allowed()), connection.name)
