"""Which person a token stands for, and what this call may see."""

import hashlib
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.utils import timezone
from oauth2_provider.models import AccessToken
from oauth2_provider.oauth2_validators import OAuth2Validator

from partstudio.platform.connections.models import Connection
from partstudio.platform.connections.rules import allowed
from partstudio.platform.identity.models import User


def signed_in_lately(user: User) -> bool:
    """Someone disabled at the sign-in provider can no longer sign in, so their clients stop."""
    limit = timezone.now() - timedelta(days=settings.MCP_SIGN_IN_DAYS)
    return user.is_active and user.last_login is not None and user.last_login > limit


class Validator(OAuth2Validator):
    def validate_refresh_token(
        self, refresh_token: Any, client: Any, request: Any, *args: Any, **kwargs: Any
    ) -> bool:
        # Refused here too, so the client opens the sign-in instead of trying again.
        fine = super().validate_refresh_token(refresh_token, client, request, *args, **kwargs)
        return bool(fine) and signed_in_lately(request.user)


def user_for(authorization: str) -> User | None:
    """The person limited to what the connection may see, from an Authorization header.

    Everything is read again on every call, so a removed role, a disabled account, a changed
    policy and a disconnected client take effect at once.
    """
    scheme, _, text = authorization.partition(" ")
    if scheme.lower() != "bearer" or not text.strip():
        return None
    checksum = hashlib.sha256(text.strip().encode()).hexdigest()
    token = AccessToken.objects.select_related("user").filter(token_checksum=checksum).first()
    if (
        token is None
        or not token.is_valid([settings.MCP_SCOPE])
        or token.resource != [settings.MCP_URL]  # issued for this endpoint only
        or token.user is None
        or not signed_in_lately(token.user)
    ):
        return None
    connection = Connection.objects.filter(
        user=token.user, application=token.application_id
    ).first()
    if connection is None or token.created < connection.created_at:
        return None
    now = timezone.now()
    if connection.last_used_at is None or now - connection.last_used_at > timedelta(minutes=1):
        Connection.objects.filter(pk=connection.pk).update(last_used_at=now)
    granted = connection.granted.values_list("privilege", flat=True)
    return token.user.limited_to(frozenset(granted) & allowed())
