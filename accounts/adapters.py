from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.providers.base import AuthProcess
from django.http import HttpResponseForbidden


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request):
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        # The provider decides who may reach PartStudio. New users have no privileges.
        return True

    def pre_social_login(self, request, sociallogin):
        # Identities are matched by provider and subject only. Adding a second
        # identity to an account needs a reviewed procedure, not a link.
        if sociallogin.state.get("process") == AuthProcess.CONNECT:
            raise ImmediateHttpResponse(HttpResponseForbidden("Linking accounts is not allowed."))
