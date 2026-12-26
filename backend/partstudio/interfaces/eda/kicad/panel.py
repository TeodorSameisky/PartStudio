"""KiCad's panel “Remote Symbols”, which shows a page of PartStudio.

1. Somebody enters the address of PartStudio. KiCad asks `provider` where everything is.
2. They sign in with their browser (see `interfaces/web/oauth.py`), and KiCad keeps the tokens.
3. Whenever KiCad loads the page, it first gets an address from `start` that works once. `enter`
   leaves a cookie there, with which the page can read the library.
4. Without tokens KiCad opens the page itself, and there the cookie is removed again. PartStudio
   learns in no other way that somebody clicked “Sign Out” in the settings of the panel.

What the page shows is in `interfaces/api/components.py`, and the page in `frontend/src/panel`.
"""

import json
from typing import Any

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_safe

from partstudio.interfaces import panel_cookie
from partstudio.platform.connections.panel import new_code, redeem

MOST_BYTES = 200 * 1024 * 1024  # KiCad wants to know. All files of a part come in one answer.


@login_not_required
@require_safe
def provider(request: HttpRequest) -> JsonResponse:
    """KiCad's format for this is `kicad-remote-provider-metadata-v1`."""

    def address(name: str) -> str:
        return settings.BASE_URL + reverse(name)

    description: dict[str, Any] = {
        "provider_name": "PartStudio",
        "provider_version": "1",
        "api_base_url": address("kicad-panel"),
        "panel_url": address("kicad-panel"),
        "session_bootstrap_url": address("kicad-panel-start"),
        "auth": {
            "type": "oauth2",
            "metadata_url": address("oauth2_provider:oauth-server-metadata"),
            "client_id": settings.KICAD_CLIENT,
            "scopes": [settings.KICAD_SCOPE],
        },
        "capabilities": {"web_ui_v1": True, "inline_payloads_v1": True},
        "max_download_bytes": MOST_BYTES,
        "supported_asset_types": ["symbol", "footprint"],
    }
    if not settings.HTTPS:  # only for trying it: KiCad then accepts this computer
        description["allow_insecure_localhost"] = True
    return JsonResponse(description, json_dumps_params={"indent": 2})


@csrf_exempt  # KiCad sends no cookies here
@login_not_required
@never_cache
@require_POST
def start(request: HttpRequest) -> JsonResponse:
    """KiCad also sends an address to which it wants to go. There is only one page."""
    try:
        token = json.loads(request.body)["access_token"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return JsonResponse({"error": "Send the access token as JSON."}, status=400)
    code = new_code(str(token))
    if code is None:
        return JsonResponse({"error": "Sign in to PartStudio again."}, status=401)
    return JsonResponse(
        {"nonce_url": settings.BASE_URL + reverse("kicad-panel-enter", args=[code])}
    )


@login_not_required
@never_cache
@require_safe
def enter(request: HttpRequest, code: str) -> HttpResponse:
    """If the code does not count any more, the page asks to sign in."""
    sign_in = redeem(code)
    if sign_in is None:
        return redirect("kicad-panel")
    answer = redirect("kicad-panel-parts")
    panel_cookie.leave(answer, sign_in)
    return answer
