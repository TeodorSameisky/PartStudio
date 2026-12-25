import logging
import re
import time
import uuid
from collections.abc import Callable
from typing import Any

from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.http import HttpRequest, HttpResponse
from django.http.response import HttpResponseBase

from partstudio.core.context import request_id

logger = logging.getLogger("partstudio.requests")

type Handler = Callable[[HttpRequest], HttpResponse]

POLICY = {
    "default-src": "'self'",
    "img-src": "'self' data: blob:",
    "object-src": "'none'",
    "base-uri": "'none'",
    "frame-ancestors": "'none'",
    "form-action": "'self'",
}


def content_security_policy(**changes: str) -> str:
    """The rules for a page: everything comes from PartStudio itself, and no inline scripts."""
    rules = POLICY | {name.replace("_", "-"): value for name, value in changes.items()}
    return "; ".join(f"{name} {value}" for name, value in rules.items())


class RequestLogMiddleware:
    """Gives every request an ID and writes one line about it."""

    def __init__(self, get_response: Handler) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        given = request.headers.get("X-Request-ID", "")
        current = given if re.fullmatch(r"[\w.-]{8,64}", given) else uuid.uuid4().hex
        token, started = request_id.set(current), time.monotonic()
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = current
            if not request.path.startswith("/static/"):
                self._log(request, response, time.monotonic() - started)
            return response
        finally:
            request_id.reset(token)

    def _log(self, request: HttpRequest, response: HttpResponse, seconds: float) -> None:
        # Without the query, because searches can say a lot about what a company works on.
        user = getattr(request, "user", None)
        details = {
            "method": request.method,
            "path": request.path,
            "status": response.status_code,
            "milliseconds": round(seconds * 1000),
            "user": str(user.pk) if user and user.is_authenticated else "",
        }
        logger.info("%s %s %s", request.method, request.path, response.status_code, extra=details)


class ContentSecurityPolicyMiddleware:
    def __init__(self, get_response: Handler) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", content_security_policy())
        return response


class SignInRequiredMiddleware(LoginRequiredMiddleware):
    """Sends everyone else to the sign-in page. The API answers with an error instead."""

    def process_view(
        self, request: HttpRequest, view_func: Any, view_args: Any, view_kwargs: Any
    ) -> HttpResponseBase | None:
        if request.path.startswith("/api/"):
            return None
        return super().process_view(request, view_func, view_args, view_kwargs)
