"""The page of PartStudio in KiCad's panel “Remote Symbols”.

KiCad signs in like an AI client and keeps the tokens. For the page it exchanges a token for a
code that works once, because it can only give the page an address, and others may see addresses.
From then on the page belongs to this sign-in: it ends when KiCad signs out.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache
from oauth2_provider.models import RefreshToken

from partstudio.core.keys import new_key
from partstudio.platform.connections.tokens import signed_in_lately, use_connection, valid_token
from partstudio.platform.identity.models import User

CODE_LASTS = 60  # seconds


def new_code(token: str) -> str | None:
    """For the holder of a token. There is none without a valid one."""
    found = valid_token(token, settings.KICAD_SCOPE, settings.KICAD_URL)
    if found is None or not signed_in_lately(found.user, settings.KICAD_SIGN_IN_DAYS):
        return None
    code = new_key()
    # Renewed tokens belong to the same family, so this names the sign-in.
    cache.set(_place(code), str(found.refresh_token.token_family), CODE_LASTS)
    return code


def redeem(code: str) -> str | None:
    """The sign-in to which the code belongs, for the first one who asks."""
    sign_in: str | None = cache.get(_place(code))
    return sign_in if sign_in and cache.delete(_place(code)) else None


def _place(code: str) -> str:
    return f"kicad-panel:{hashlib.sha256(code.encode()).hexdigest()}"


def person_signed_in(sign_in: str) -> User | None:
    """Who signed in, limited to reading the library. Everything is checked on every request."""
    token = (
        RefreshToken.objects.select_related("user")
        .filter(token_family=sign_in, revoked=None, application__client_id=settings.KICAD_CLIENT)
        .first()
    )
    if token is None or not signed_in_lately(token.user, settings.KICAD_SIGN_IN_DAYS):
        return None
    connection = use_connection(token.user, token.application_id)
    if connection is None:
        return None
    granted = connection.granted.values_list("privilege", flat=True)
    limited: User = token.user.limited_to(granted)
    return limited
