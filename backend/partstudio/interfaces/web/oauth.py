"""Sign-in for AI clients and for KiCad. PartStudio is an OAuth server only for its own data."""

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

from allauth.account.adapter import get_adapter
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.http.response import HttpResponseBase
from oauth2_provider.models import AccessToken, Application
from oauth2_provider.views import AuthorizationView, DynamicClientRegistrationView

from partstudio.core.errors import DomainError
from partstudio.interfaces.web.middleware import content_security_policy
from partstudio.platform.connections.models import Connection
from partstudio.platform.connections.rules import (
    LIBRARY,
    connect,
    connect_kicad,
    grantable,
    tidy,
)
from partstudio.platform.identity.privileges import Privilege

LOOPBACK = ("localhost", "127.0.0.1", "::1")
REGISTRATIONS_PER_HOUR = 30
SUGGESTED = [Privilege.PART_VIEW.value, Privilege.PRODUCT_VIEW.value]


def _safe_address(uri: Any) -> bool:
    """Codes may only go to a web address with https, or to an app on the user's computer."""
    try:
        parts = urlsplit(uri)
        host = parts.hostname
    except (ValueError, AttributeError):
        return False
    return bool(host) and (parts.scheme == "https" or (parts.scheme == "http" and host in LOOPBACK))


def _describe(application: Application, redirect_uri: str) -> dict[str, str]:
    host = urlsplit(redirect_uri).hostname or ""
    publisher = ""
    if application.registration_source == Application.RegistrationSource.CIMD:
        publisher = urlsplit(application.client_id).hostname or ""  # proven by its address
    return {
        "name": application.name or publisher or host,
        "publisher": publisher,
        "target": "" if host in LOOPBACK else host,
    }


def authorize(request: HttpRequest) -> HttpResponseBase:
    """Every program that wants to sign in sends the person here."""
    sent = request.POST if request.method == "POST" else request.GET
    page: type[Authorize] = ConnectClient
    if sent.get("client_id") == settings.KICAD_CLIENT:
        page = ConnectKicad
    elif not settings.MCP_ENABLED:
        raise Http404
    answer: HttpResponseBase = page.as_view()(request)
    return answer


class Authorize(AuthorizationView):
    """A page where the person agrees. The answer leads back to the program."""

    resource = ""  # for what the code and its tokens are good, whatever was asked for

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        response: HttpResponse = super().dispatch(request, *args, **kwargs)
        # The answer to the form leads on to the client, which can be any address.
        policy = content_security_policy(form_action="'self' https: http:")
        response["Content-Security-Policy"] = policy
        return response

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        # A client could otherwise ask to skip this page.
        wanted = request.GET.copy()
        wanted.pop("approval_prompt", None)
        request.GET = wanted  # type: ignore[assignment]
        response: HttpResponse = super().get(request, *args, **kwargs)
        return response

    def form_valid(self, form: Any) -> HttpResponse:
        data = form.cleaned_data
        if set(data["resource"].split()) - {self.resource}:
            form.add_error(None, f"Use the address {self.resource} in your AI client.")
            return self.form_invalid(form)
        data["resource"] = self.resource
        if not _safe_address(data["redirect_uri"]):
            form.add_error(None, "This client uses an address that is not allowed.")
            return self.form_invalid(form)
        if not data["allow"]:
            return self._answer(form)
        application = Application.objects.filter(client_id=data["client_id"]).first()
        if application is None:
            raise Http404
        try:
            with transaction.atomic():
                self.connect(application, data["redirect_uri"])
                response = self._answer(form)
                answer = parse_qs(urlsplit(response.get("Location", "")).query)
                if "code" not in answer:  # refused: do not keep the connection either
                    transaction.set_rollback(True)
        except DomainError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        tidy()
        return response

    def connect(self, application: Application, redirect_uri: str) -> None:
        raise NotImplementedError

    def form_invalid(self, form: Any) -> HttpResponse:
        response: HttpResponse = super().form_invalid(form)
        return response

    def _answer(self, form: Any) -> HttpResponse:
        response: HttpResponse = super().form_valid(form)
        return response


class ConnectClient(Authorize):
    """Here people decide what an AI client may do."""

    template_name = "web/connect.html"
    resource = settings.MCP_URL

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context_data(**kwargs)
        client_id = context.get("client_id") or self.request.POST.get("client_id")
        redirect_uri = context.get("redirect_uri") or self.request.POST.get("redirect_uri")
        application = Application.objects.filter(client_id=client_id).first()
        if application and not (redirect_uri and _safe_address(redirect_uri)):
            context["error"] = {"description": "This client uses an address that is not allowed."}
        elif application:
            user = self.request.user
            context["client"] = _describe(application, redirect_uri)
            choices = grantable(user)
            context["reading"] = [one for one in choices if not one.prepares]
            context["preparing"] = [one for one in choices if one.prepares]
            context["chosen"] = self._chosen(application)
        return context

    def _chosen(self, application: Application) -> list[str]:
        if self.request.method == "POST":  # something was wrong with these
            return self.request.POST.getlist("privileges")
        existing = Connection.objects.filter(user=self.request.user, application=application)
        if before := existing.first():
            return list(before.granted.values_list("privilege", flat=True))
        return SUGGESTED

    def connect(self, application: Application, redirect_uri: str) -> None:
        name = _describe(application, redirect_uri)["name"]
        sent = self.request.POST.getlist("privileges")
        chosen = [Privilege(code) for code in sent if code in Privilege.values]
        connect(self.request.user, application, name, chosen)


class ConnectKicad(Authorize):
    """There is nothing to choose, but nobody else can start this for the person."""

    template_name = "web/connect_kicad.html"
    resource = settings.KICAD_URL

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context_data(**kwargs)
        context["missing"] = [one for one in LIBRARY if not self.request.user.may(one)]
        return context

    def connect(self, application: Application, redirect_uri: str) -> None:
        connect_kicad(self.request.user, application)


class Register(DynamicClientRegistrationView):
    """Lets a client introduce itself. That alone gives it access to nothing."""

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not self._acceptable(request.body):
            problem = {
                "error": "invalid_client_metadata",
                "error_description": "Send https or local redirect_uris for authorization_code.",
            }
            return JsonResponse(problem, status=400)
        response: HttpResponse = super().post(request, *args, **kwargs)
        if response.status_code != 201:
            return response
        # Registrations cannot be changed later, so the key for that is withdrawn.
        answer = json.loads(response.content)
        answer.pop("registration_access_token")
        answer.pop("registration_client_uri")
        AccessToken.objects.filter(application__client_id=answer["client_id"]).delete()
        return JsonResponse(answer, status=201)

    def _acceptable(self, body: bytes) -> bool:
        try:
            data = json.loads(body)
            uris = data.get("redirect_uris")
            grants = set(data.get("grant_types", ["authorization_code"]))
            return (
                len(body) <= 10_000
                and isinstance(uris, list)
                and 0 < len(uris) <= 10
                and all(isinstance(uri, str) and _safe_address(uri) for uri in uris)
                and isinstance(data.get("client_name", ""), str)
                and "authorization_code" in grants
            )
        except (ValueError, TypeError, AttributeError, RecursionError):
            return False


class LimitedRegistration:
    """Anyone may register, but not flood the database."""

    def has_permission(self, request: HttpRequest) -> bool:
        key = f"mcp-register:{get_adapter().get_client_ip(request)}"
        cache.add(key, 0, 3600)
        return cache.incr(key) <= REGISTRATIONS_PER_HOUR


@login_not_required
def no_management(request: HttpRequest, client_id: str) -> HttpResponse:
    raise Http404


@login_not_required
def protected_resource(request: HttpRequest, path: str = "") -> HttpResponse:
    """Tells a client where to sign in for the MCP endpoint (RFC 9728)."""
    if path not in ("", settings.MCP_URL.rsplit("/", 1)[1]):
        raise Http404
    response = JsonResponse(
        {
            "resource": settings.MCP_URL,
            "authorization_servers": [settings.BASE_URL],
            "scopes_supported": [settings.MCP_SCOPE],
            "bearer_methods_supported": ["header"],
            "resource_name": "PartStudio",
        }
    )
    response["Access-Control-Allow-Origin"] = "*"
    return response
