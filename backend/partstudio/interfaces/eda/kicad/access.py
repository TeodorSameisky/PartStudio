"""Requests with the key of a computer instead of a signed-in person."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse
from django.http.response import HttpResponseBase
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from partstudio.core.errors import Denied
from partstudio.platform.connections.tool_keys import person_with

type View = Callable[..., HttpResponseBase]


def opened_by_key(view: View, *, is_use: bool = True) -> View:
    """The key stands in the header, or in the address where KiCad cannot send a header."""

    @wraps(view)
    def checked(request: HttpRequest, **parts: Any) -> HttpResponseBase:
        scheme, _, text = request.headers.get("Authorization", "").partition(" ")
        key = parts.get("key") or (text.strip() if scheme == "Token" else "")
        try:
            person = person_with(key, _program(request) if is_use else "")
        except Denied as error:
            return HttpResponse(str(error), status=403, content_type="text/plain")
        if person is None:
            answer = HttpResponse("Unknown key.", status=401, content_type="text/plain")
            answer["WWW-Authenticate"] = "Token"
            return answer
        request.user = person
        return view(request, **parts)

    return login_not_required(never_cache(require_safe(checked)))


def _program(request: HttpRequest) -> str:
    """`KiCad 11.0.1`. People should notice if anything else uses their key."""
    first = request.headers.get("User-Agent", "").partition(" ")[0]
    return first.replace("/", " ") if first.startswith("KiCad/") else "Another program"
