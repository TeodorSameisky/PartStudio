"""Security keys, such as a YubiKey: the second factor of the emergency administrator.

Only this account has a password, because it has to work without the sign-in provider. Everybody
else gets a second factor from the provider.

The app "mfa" of allauth keeps the keys, and it asks for one after the password as soon as an
account has one. Here is what surrounds that: who can have keys, and how they come and go.
"""

from typing import Any
from urllib.parse import urlsplit

from allauth.account.adapter import get_adapter as account_adapter
from allauth.account.internal.flows import reauthentication
from allauth.core import context
from allauth.mfa.adapter import DefaultMFAAdapter
from allauth.mfa.models import Authenticator
from allauth.mfa.webauthn.forms import AuthenticateWebAuthnForm
from allauth.mfa.webauthn.internal import auth
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet

from partstudio.core.errors import Conflict, Denied, Invalid
from partstudio.platform.audit.log import record
from partstudio.platform.identity.models import User


class Adapter(DefaultMFAAdapter):
    error_messages = DefaultMFAAdapter.error_messages | {
        "incorrect_code": "This security key was not accepted. Please try again."
    }

    def get_public_key_credential_rp_entity(self) -> dict[str, str]:
        # A key belongs to this host name for good and works at no other.
        return {"id": urlsplit(settings.BASE_URL).hostname or "", "name": "PartStudio"}


class SignInForm(AuthenticateWebAuthnForm):
    """Refuses a damaged answer like a wrong key. Some of them would stop allauth with an error."""

    def clean_credential(self) -> Authenticator:
        try:
            return super().clean_credential()
        except (KeyError, AttributeError) as error:
            raise Adapter().validation_error("incorrect_code") from error


def keys_of(user: User) -> QuerySet[Authenticator]:
    kind = Authenticator.Type.WEBAUTHN
    return Authenticator.objects.filter(user=user, type=kind).order_by("created_at", "pk")


def _need_password(user: User, password: str) -> None:
    """An open session alone cannot change how somebody signs in.

    Wrong passwords count together with those of the sign-in page. Never call this inside a
    transaction: the error would undo the counting.
    """
    try:
        correct = account_adapter().reauthenticate(user, password)
    except ValidationError as error:
        raise Conflict("Too many wrong passwords. Please wait five minutes.") from error
    if not correct:
        raise Invalid(fields={"password": "This password is not correct."})


def begin(user: User, password: str) -> dict[str, Any]:
    """What the browser needs to register a new key. `add` has to follow within five minutes."""
    if not user.is_superuser:
        raise Denied("Only the emergency administrator signs in with a password.")
    _need_password(user, password)
    reauthentication.reauthenticate_by_password(context.request)
    options: dict[str, Any] = auth.begin_registration(user, passwordless=False)["publicKey"]
    # A key that can be plugged in or held to the device, not one that is part of this computer.
    options["authenticatorSelection"]["authenticatorAttachment"] = "cross-platform"
    options["hints"] = ["security-key"]
    return options


def add(user: User, name: str, credential: dict[str, Any]) -> Authenticator:
    """Register the key that answered. From then on the password alone is not enough."""
    if not reauthentication.did_recently_reauthenticate(context.request):
        raise Conflict("This took too long. Please start again.")
    try:
        auth.parse_registration_response(credential)
        auth.complete_registration(credential)
    except (ValidationError, KeyError, AttributeError) as error:  # the last two: damaged data
        raise Invalid("This security key was not accepted. Please start again.") from error
    with transaction.atomic():
        # The person has already touched the key, so an empty name is no reason to refuse it.
        key: Authenticator = auth.WebAuthn.add(
            user, name.strip() or "Security key", credential
        ).instance
        record(user, "user.security_key_added", user, after={"security_key": str(key)})
    return key


def remove(user: User, key: Authenticator, password: str) -> None:
    _need_password(user, password)
    with transaction.atomic():
        _forget(user, user, key)


@transaction.atomic
def remove_all(user: User) -> int:
    """For somebody who lost their keys. Only a command on the server does this."""
    keys = list(keys_of(user))
    for key in keys:
        _forget(None, user, key)
    return len(keys)


def _forget(actor: User | None, user: User, key: Authenticator) -> None:
    record(actor, "user.security_key_removed", user, before={"security_key": str(key)})
    key.delete()
