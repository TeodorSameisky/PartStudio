from django.urls import include, path
from oauth2_provider import views as oauth_views

from connections import oauth, protocol, views

# Only what MCP sign-in needs. The library's other pages are deliberately not routed.
oauth_patterns = [
    path(
        ".well-known/oauth-authorization-server",
        oauth_views.OAuthServerMetadataView.as_view(),
        name="oauth-server-metadata",
    ),
    path("oauth/authorize/", oauth.Authorize.as_view(), name="authorize"),
    path("oauth/token/", oauth_views.TokenView.as_view(), name="token"),
    path("oauth/revoke/", oauth_views.RevokeTokenView.as_view(), name="revoke-token"),
    path("oauth/register/", oauth.Register.as_view(), name="dcr-register"),
    path("oauth/register/<str:client_id>/", oauth.no_management, name="dcr-register-management"),
]

urlpatterns = [
    path("", include((oauth_patterns, "oauth2_provider"))),
    path(".well-known/oauth-protected-resource", oauth.protected_resource),
    path(".well-known/oauth-protected-resource/<path:path>", oauth.protected_resource),
    path("mcp", protocol.endpoint, name="mcp"),
    path("connections/", views.mine, name="connections"),
    path("connections/administration/", views.administration, name="connection_admin"),
    path("connections/<uuid:pk>/", views.edit, name="connection_edit"),
    path("connections/<uuid:pk>/disconnect/", views.disconnect, name="connection_disconnect"),
]
