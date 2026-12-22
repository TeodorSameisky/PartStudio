"""Sign-in for AI clients. PartStudio is the OAuth server for its own MCP endpoint only."""

import json
from urllib.parse import parse_qs, urlsplit

from allauth.account.adapter import get_adapter
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from oauth2_provider.models import AccessToken, Application
from oauth2_provider.views import AuthorizationView, DynamicClientRegistrationView

from connections import services
from connections.models import Connection

LOOPBACK = ("localhost", "127.0.0.1", "::1")
REGISTRATIONS_PER_HOUR = 30


def _safe_address(uri):
    """Codes may only go to a web address with https, or to an app on the user's computer."""
    try:
        parts = urlsplit(uri)
        host = parts.hostname
    except (ValueError, AttributeError):
        return False
    return bool(host) and (parts.scheme == "https" or (parts.scheme == "http" and host in LOOPBACK))


def _describe(application, redirect_uri):
    host = urlsplit(redirect_uri).hostname
    publisher = ""
    if application.registration_source == Application.RegistrationSource.CIMD:
        publisher = urlsplit(application.client_id).hostname  # proven by its address
    return {
        "name": application.name or publisher or host,
        "publisher": publisher,
        "target": "" if host in LOOPBACK else host,
    }


class Authorize(AuthorizationView):
    """The page where a user decides what a client may see."""

    template_name = "connections/authorize.html"

    def get(self, request, *args, **kwargs):
        # A client could otherwise ask to skip this page.
        request.GET = request.GET.copy()
        request.GET.pop("approval_prompt", None)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        client_id = context.get("client_id") or self.request.POST.get("client_id")
        redirect_uri = context.get("redirect_uri") or self.request.POST.get("redirect_uri")
        application = Application.objects.filter(client_id=client_id).first()
        if application and not (redirect_uri and _safe_address(redirect_uri)):
            context["error"] = {"description": "This client uses an address that is not allowed."}
        elif application:
            context["client"] = _describe(application, redirect_uri)
            context["choices"] = services.grantable(self.request.user)
            existing = Connection.objects.filter(
                user=self.request.user, application=application
            ).first()
            if existing:
                context["chosen"] = list(existing.granted.values_list("privilege", flat=True))
            else:
                context["chosen"] = ["part.view", "product.view"]
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        # The code and its token are only good for the MCP endpoint, whatever was asked for.
        if set(data["resource"].split()) - {settings.MCP_URL}:
            form.add_error(None, f"Use the address {settings.MCP_URL} in your AI client.")
            return self.form_invalid(form)
        data["resource"] = settings.MCP_URL
        if not _safe_address(data["redirect_uri"]):
            form.add_error(None, "This client uses an address that is not allowed.")
            return self.form_invalid(form)
        if not data["allow"]:
            return super().form_valid(form)
        application = Application.objects.filter(client_id=data["client_id"]).first()
        if application is None:
            raise Http404
        name = _describe(application, data["redirect_uri"])["name"]
        chosen = self.request.POST.getlist("privileges")
        try:
            with transaction.atomic():
                services.connect(self.request.user, application, name, chosen)
                response = super().form_valid(form)
                sent = parse_qs(urlsplit(response.get("Location", "")).query)
                if "code" not in sent:  # refused: do not keep the connection either
                    transaction.set_rollback(True)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        services.tidy()
        return response


class Register(DynamicClientRegistrationView):
    """Lets a client introduce itself. That alone gives it access to nothing."""

    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body)
            uris = data.get("redirect_uris")
            grants = set(data.get("grant_types", ["authorization_code"]))
            fine = (
                len(request.body) <= 10_000
                and isinstance(uris, list)
                and 0 < len(uris) <= 10
                and all(isinstance(uri, str) and _safe_address(uri) for uri in uris)
                and isinstance(data.get("client_name", ""), str)
                and "authorization_code" in grants
            )
        except (ValueError, TypeError, AttributeError):
            fine = False
        if not fine:
            problem = {
                "error": "invalid_client_metadata",
                "error_description": "Send https or local redirect_uris for authorization_code.",
            }
            return JsonResponse(problem, status=400)
        response = super().post(request, *args, **kwargs)
        if response.status_code != 201:
            return response
        # Registrations cannot be changed later, so the key for that is withdrawn.
        answer = json.loads(response.content)
        answer.pop("registration_access_token")
        answer.pop("registration_client_uri")
        AccessToken.objects.filter(application__client_id=answer["client_id"]).delete()
        return JsonResponse(answer, status=201)


class LimitedRegistration:
    """Anyone may register, but not flood the database."""

    def has_permission(self, request):
        key = f"mcp-register:{get_adapter().get_client_ip(request)}"
        cache.add(key, 0, 3600)
        return cache.incr(key) <= REGISTRATIONS_PER_HOUR


@login_not_required
def no_management(request, client_id):
    raise Http404


@login_not_required
def protected_resource(request, path=""):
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
