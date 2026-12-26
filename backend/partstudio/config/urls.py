from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.urls import include, path, re_path
from django.views.defaults import server_error

from partstudio.interfaces.api import errors
from partstudio.interfaces.api.app import api
from partstudio.interfaces.eda.kicad import urls as kicad
from partstudio.interfaces.mcp import protocol as mcp
from partstudio.interfaces.web import urls as web
from partstudio.interfaces.web import views

urlpatterns = [
    path("api/v1/", api.urls),
    re_path(r"^api(?:/|$)", errors.unknown_address),
    *web.sign_in,
    *web.oauth_server,
    *kicad.sign_in,
    path("kicad/panel", views.kicad_panel, name="kicad-panel"),
    path("kicad/panel/parts", views.kicad_panel_parts, name="kicad-panel-parts"),
    path("kicad/", include(kicad)),
]
if settings.MCP_ENABLED:
    urlpatterns += [path("mcp", mcp.endpoint, name="mcp"), *web.ai_clients]

# Everything else is an address of the app, which shows its own message for unknown ones.
urlpatterns += [
    path("", views.app, name="app"),
    re_path(r"^(?!(?:api|static|accounts|oauth|mcp|kicad|\.well-known)(?:/|$)).+$", views.app),
]


def handler500(request: HttpRequest) -> HttpResponse:
    """Programs get the usual form of an error, people get a page."""
    if request.path.startswith("/api/"):
        return errors.server_error(request)
    return server_error(request)
