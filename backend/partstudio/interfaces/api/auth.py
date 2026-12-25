"""Who is asking: the signed-in person of the browser session."""

from django.http import HttpRequest

from partstudio.platform.identity.models import User


class Request(HttpRequest):
    """Every operation needs a signed-in person, so `user` never is an anonymous one."""

    user: User
