"""Sign-in through the company's identity provider."""

import logging
from collections.abc import Mapping
from typing import Any

from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.signals import user_logged_in
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialLogin
from allauth.socialaccount.providers.base import AuthError, AuthProcess
from django.conf import settings
from django.dispatch import receiver
from django.http import HttpRequest, HttpResponseForbidden

from partstudio.platform.identity.models import User
from partstudio.platform.identity.roles import sync_group_roles

logger = logging.getLogger(__name__)


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest, sociallogin: SocialLogin) -> bool:
        # The provider decides who may reach PartStudio. New users have no privileges.
        return True

    def pre_social_login(self, request: HttpRequest, sociallogin: SocialLogin) -> None:
        # Identities are matched by provider and subject only. Adding a second identity to an
        # account needs a reviewed procedure, not a link.
        if sociallogin.state.get("process") == AuthProcess.CONNECT:
            raise ImmediateHttpResponse(HttpResponseForbidden("Linking accounts is not allowed."))

    def on_authentication_error(
        self,
        request: HttpRequest,
        provider: Any,
        error: Any = None,
        exception: Exception | None = None,
        extra_context: dict[str, Any] | None = None,
    ) -> None:
        """The page tells the person only that it failed, so the reason goes to the log."""
        if error == AuthError.CANCELLED:
            return
        if exception:
            reason = f"{type(exception).__name__}: {exception.__cause__ or exception}"
        elif "state" in (extra_context or {}):
            reason = f"The provider answered: {request.GET.get('error', 'no code')[:100]}"
        else:
            reason = "The answer belongs to no sign-in that was started in this browser"
        logger.warning("A sign-in failed. %s", reason)


def read_groups(claims: Mapping[str, Any]) -> list[str] | None:
    """Groups from the ID token (Entra ID, Authentik) or the user information."""
    for part in ("id_token", "userinfo"):
        groups = (claims.get(part) or {}).get(settings.OIDC_GROUPS_CLAIM)
        if isinstance(groups, list):
            return [str(group) for group in groups]
    return None


@receiver(user_logged_in)
def update_from_provider(
    request: HttpRequest, user: User, sociallogin: SocialLogin | None = None, **kwargs: Any
) -> None:
    """Take over the name, the address and the groups at every sign-in."""
    if sociallogin is None:
        return
    claims = sociallogin.account.extra_data
    profile = {**(claims.get("id_token") or {}), **(claims.get("userinfo") or {})}
    user.email = str(profile.get("email") or "")[:254]
    first, last = profile.get("given_name"), profile.get("family_name")
    if not first and not last:
        first, last = profile.get("name"), ""
    user.first_name = str(first or "")[:150]
    user.last_name = str(last or "")[:150]
    user.save(update_fields=["email", "first_name", "last_name"])

    groups = read_groups(claims)
    if groups is None:
        logger.warning("The sign-in provider sent no groups", extra={"user": str(user.pk)})
    sync_group_roles(user, groups or [])
