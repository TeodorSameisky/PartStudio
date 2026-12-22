"""Who is calling the MCP endpoint, and what this call may see."""

import hashlib
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from oauth2_provider.models import AccessToken

from connections.models import Connection
from connections.services import allowed


def caller(request):
    """The user limited to what the connection may see, or None.

    Everything is read again on every call, so a removed role, a disabled account, a
    changed policy and a disconnected client take effect at once.
    """
    scheme, _, text = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not text.strip():
        return None
    checksum = hashlib.sha256(text.strip().encode()).hexdigest()
    token = AccessToken.objects.select_related("user").filter(token_checksum=checksum).first()
    if (
        token is None
        or not token.is_valid([settings.MCP_SCOPE])
        or token.resource != [settings.MCP_URL]  # issued for this endpoint only
        or token.user is None
        or not token.user.is_active
    ):
        return None
    user = token.user
    connection = Connection.objects.filter(user=user, application=token.application_id).first()
    if connection is None or token.created < connection.created_at:
        return None
    now = timezone.now()
    if connection.last_used_at is None or now - connection.last_used_at > timedelta(minutes=1):
        Connection.objects.filter(pk=connection.pk).update(last_used_at=now)
    granted = connection.granted.values_list("privilege", flat=True)
    user.privileges = user.privileges & frozenset(granted) & allowed()
    return user
