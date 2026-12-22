from allauth.account import views as account_views
from allauth.socialaccount import views as social_views
from django.conf import settings
from django.urls import include, path

from accounts.views import oidc_login

# Only the sign-in pages that PartStudio needs. Self-service registration,
# password reset, and linking of identities are deliberately not routed.
urlpatterns = [
    path("accounts/login/", account_views.login, name="account_login"),
    path("accounts/logout/", account_views.logout, name="account_logout"),
    path("accounts/inactive/", account_views.account_inactive, name="account_inactive"),
    path("accounts/cancelled/", social_views.login_cancelled, name="socialaccount_login_cancelled"),
    path("accounts/error/", social_views.login_error, name="socialaccount_login_error"),
    path("accounts/oidc/<provider_id>/login/", oidc_login, name="oidc_login"),
    path("accounts/", include("allauth.socialaccount.providers.openid_connect.urls")),
    path("", include("parts.urls")),
    path("", include("sources.urls")),
    path("", include("prices.urls")),
    path("", include("products.urls")),
    path("", include("reviews.urls")),
    path("", include("costs.urls")),
    path("", include("accounts.urls")),
]
if settings.MCP_ENABLED:
    urlpatterns.append(path("", include("connections.urls")))
