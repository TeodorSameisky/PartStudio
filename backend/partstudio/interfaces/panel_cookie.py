"""The cookie of the page in KiCad's panel “Remote Symbols”.

The page has no session like a browser. So nothing that is possible there can become possible in
KiCad by mistake: only the operations of the API that ask for this cookie accept it.
"""

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from partstudio.platform.connections.panel import person_signed_in
from partstudio.platform.identity.models import User

NAME = "kicad_panel"
PATH = "/api/"


def leave(answer: HttpResponse, sign_in: str) -> None:
    """KiCad may stay open for weeks. Whether the sign-in still counts is checked every time."""
    answer.set_signed_cookie(
        NAME,
        sign_in,
        salt=NAME,
        max_age=settings.KICAD_SIGN_IN_DAYS * 24 * 60 * 60,
        path=PATH,
        secure=settings.HTTPS,
        httponly=True,
        samesite="Strict",
    )


def remove(answer: HttpResponse) -> None:
    answer.delete_cookie(NAME, path=PATH, samesite="Strict")


def person_of(request: HttpRequest) -> User | None:
    sign_in = request.get_signed_cookie(NAME, default=None, salt=NAME)
    return person_signed_in(sign_in) if sign_in else None
