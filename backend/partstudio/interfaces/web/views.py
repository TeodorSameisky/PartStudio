import logging
from functools import lru_cache

import requests
from allauth.mfa.base import views as key_views
from allauth.socialaccount.providers.openid_connect import views as provider_views
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie

logger = logging.getLogger(__name__)


@login_not_required
def oidc_login(request: HttpRequest, provider_id: str) -> HttpResponse:
    """Start the provider sign-in, with a readable page when the provider is down."""
    try:
        response: HttpResponse = provider_views.login(request, provider_id=provider_id)
    except requests.RequestException:
        logger.exception("The sign-in provider cannot be reached")
        return render(request, "socialaccount/authentication_error.html", status=503)
    return response


@login_not_required
def security_key(request: HttpRequest) -> HttpResponse:
    """The second step of the sign-in. If there is no key to ask for, the sign-in starts again.

    That happens when somebody waits here while their lost key is removed. The sign-in page would
    send them back here, and this page to the sign-in, without an end.
    """
    response: HttpResponse = key_views.authenticate(request)
    if request.user.is_anonymous and response.headers.get("Location") == reverse("account_login"):
        request.session.flush()
    return response


@lru_cache(maxsize=1)
def _built_page() -> bytes:
    return (settings.FRONTEND_DIR / "index.html").read_bytes()


@ensure_csrf_cookie
def app(request: HttpRequest) -> HttpResponse:
    """The page that loads the app. It is the same for every address, the app does the rest."""
    try:
        response = HttpResponse(_built_page())
    except FileNotFoundError:
        response = render(request, "web/not_built.html", status=503)
    # The names of its scripts change with every version, so browsers must ask again.
    response["Cache-Control"] = "no-cache"
    return response
