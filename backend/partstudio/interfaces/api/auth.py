"""Who is asking: the signed-in person of the browser session, or of KiCad's panel."""

from django.http import HttpRequest
from ninja.security import SessionAuth

from partstudio.interfaces import panel_cookie
from partstudio.platform.identity.models import User


class Request(HttpRequest):
    """Every operation needs a signed-in person, so `user` never is an anonymous one."""

    user: User


def _in_panel(request: HttpRequest) -> User | None:
    """The person is limited to reading the library, whatever else they may do."""
    if person := panel_cookie.person_of(request):
        request.user = person
        return person
    return None


# Every change also needs the CSRF token of the session.
IN_BROWSER = SessionAuth()
# Only for reading what the page in KiCad needs.
IN_KICAD = [IN_BROWSER, _in_panel]
