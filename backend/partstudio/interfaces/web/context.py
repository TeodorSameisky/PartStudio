from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.urls import reverse


def sign_in(request: HttpRequest) -> dict[str, Any]:
    """The company's sign-in provider for the templates, if there is one."""
    if not settings.OIDC_ENABLED:
        return {"oidc": None}
    url = reverse("openid_connect_login", kwargs={"provider_id": settings.OIDC_PROVIDER_ID})
    return {"oidc": {"name": settings.OIDC_PROVIDER_NAME, "url": url}}
