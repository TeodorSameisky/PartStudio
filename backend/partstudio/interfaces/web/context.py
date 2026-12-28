from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpRequest
from django.urls import reverse

# Asks who it is although somebody is still signed in at the provider. Entra ID understands only the
# first. Authentik needs the second: a sign-in there that is older than ten seconds does not count.
ANOTHER_ACCOUNT = urlencode({"prompt": "select_account", "max_age": 10})


def sign_in(request: HttpRequest) -> dict[str, Any]:
    """The company's sign-in provider for the templates, if there is one."""
    if not settings.OIDC_ENABLED:
        return {"oidc": None}
    url = reverse("openid_connect_login", kwargs={"provider_id": settings.OIDC_PROVIDER_ID})
    other = f"{url}?{urlencode({'auth_params': ANOTHER_ACCOUNT})}"
    return {"oidc": {"name": settings.OIDC_PROVIDER_NAME, "url": url, "other_url": other}}
