from django.conf import settings
from django.urls import reverse


def sign_in(request):
    if not settings.OIDC_ENABLED:
        return {"oidc": None}
    url = reverse("openid_connect_login", kwargs={"provider_id": settings.OIDC_PROVIDER_ID})
    return {"oidc": {"name": settings.OIDC_PROVIDER_NAME, "url": url}}
