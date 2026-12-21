import logging

from allauth.account.signals import user_logged_in
from django.conf import settings
from django.dispatch import receiver

from accounts import services

logger = logging.getLogger(__name__)


def read_groups(claims):
    """Groups from the ID token (Entra ID, Authentik) or the user information."""
    for part in ("id_token", "userinfo"):
        groups = (claims.get(part) or {}).get(settings.OIDC_GROUPS_CLAIM)
        if isinstance(groups, list):
            return [str(group) for group in groups]
    return None


@receiver(user_logged_in)
def update_from_provider(request, user, sociallogin=None, **kwargs):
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
        logger.warning("Sign-in provider sent no group list for user %s", user.pk)
    services.sync_group_roles(user, groups or [])
