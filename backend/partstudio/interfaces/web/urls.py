from allauth.account import views as account_views
from allauth.socialaccount import views as social_views
from allauth.socialaccount.providers.openid_connect import views as provider_views
from django.conf import settings
from django.urls import URLPattern, URLResolver, include, path
from oauth2_provider import views as oauth_views

from partstudio.interfaces.web import oauth, views

# Only the sign-in pages that PartStudio needs. Registration, password reset and linking of
# identities are deliberately not routed.
sign_in: list[URLPattern | URLResolver] = [
    path("accounts/login/", account_views.login, name="account_login"),
    path("accounts/login/key/", views.security_key, name="mfa_authenticate"),
    path("accounts/logout/", account_views.logout, name="account_logout"),
    path("accounts/inactive/", account_views.account_inactive, name="account_inactive"),
    path("accounts/cancelled/", social_views.login_cancelled, name="socialaccount_login_cancelled"),
    path("accounts/error/", social_views.login_error, name="socialaccount_login_error"),
    path("accounts/oidc/<provider_id>/login/", views.oidc_login, name="openid_connect_login"),
    path(
        "accounts/oidc/<provider_id>/login/callback/",
        provider_views.callback,
        name="openid_connect_callback",
    ),
]

# Only what programs need to sign in. The library's other pages are deliberately not routed.
_oauth_server = [
    path(
        ".well-known/oauth-authorization-server",
        oauth_views.OAuthServerMetadataView.as_view(),
        name="oauth-server-metadata",
    ),
    path("oauth/authorize/", oauth.authorize, name="authorize"),
    path("oauth/token/", oauth_views.TokenView.as_view(), name="token"),
    path("oauth/revoke/", oauth_views.RevokeTokenView.as_view(), name="revoke-token"),
]
if settings.MCP_ENABLED:  # KiCad is known already
    _oauth_server += [
        path("oauth/register/", oauth.Register.as_view(), name="dcr-register"),
        path(
            "oauth/register/<str:client_id>/", oauth.no_management, name="dcr-register-management"
        ),
    ]
oauth_server = [path("", include((_oauth_server, "oauth2_provider")))]

ai_clients = [
    path(".well-known/oauth-protected-resource", oauth.protected_resource),
    path(".well-known/oauth-protected-resource/<path:path>", oauth.protected_resource),
]
