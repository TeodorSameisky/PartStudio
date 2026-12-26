"""Keys for programs that cannot sign in, such as KiCad. All a key can do is read the library."""

import hashlib
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from partstudio.core.errors import Denied
from partstudio.core.keys import new_key
from partstudio.core.models import lock
from partstudio.core.text import one_line
from partstudio.platform.audit.log import record
from partstudio.platform.connections.models import ToolKey
from partstudio.platform.connections.rules import LIBRARY
from partstudio.platform.connections.tokens import signed_in_lately
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


def _checksum(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@transaction.atomic
def create_key(user: User, computer: str) -> tuple[ToolKey, str]:
    """Returns the key itself too. Nobody can see it again later."""
    for privilege in LIBRARY:
        require(user, privilege)
    key = new_key()
    created = ToolKey(user=user, name=one_line(computer), checksum=_checksum(key))
    created.save_checked()
    record(user, "tool_key.created", created, after=_state(created))
    return created, key


@transaction.atomic
def remove_key(actor: User, key: ToolKey) -> None:
    """Works at once: the next request with it is refused."""
    if key.user_id != actor.pk:
        require(actor, Privilege.USER_MANAGE)
    key = lock(key)
    record(actor, "tool_key.removed", key, before=_state(key))
    key.delete()


def _state(key: ToolKey) -> dict[str, str]:
    return {"computer": key.name, "person": str(key.user)}


def person_with(key: str, program: str = "") -> User | None:
    """Whose key it is, limited to reading the library. Everything is checked on every call.

    With the name of the program it counts as a use.
    """
    found = ToolKey.objects.select_related("user").filter(checksum=_checksum(key)).first()
    if found is None or not found.user.is_active:
        return None
    if not signed_in_lately(found.user, settings.KICAD_SIGN_IN_DAYS):
        raise Denied("Sign in to PartStudio once, and this key works again.")
    person = found.user.limited_to(LIBRARY)
    for privilege in LIBRARY:
        require(person, privilege)
    if program:
        _note_use(found, one_line(program)[:60])
    return person


def note_package(key: str, made_at: datetime) -> None:
    """The computer with this key loads the package that was made then."""
    ToolKey.objects.filter(checksum=_checksum(key)).update(package_at=made_at)


def package_in_use(user: User) -> datetime | None:
    """When the package was made that this person has on the computer they used last."""
    used = ToolKey.objects.filter(user=user, last_used_at__isnull=False)
    latest = used.order_by(F("last_used_at").desc()).first()
    return latest.package_at if latest else None


def _note_use(key: ToolKey, program: str) -> None:
    """Not on every request, because KiCad sends many of them in a row."""
    now = timezone.now()
    lately = key.last_used_at is not None and now - key.last_used_at < timedelta(minutes=1)
    if not lately or key.program != program:
        ToolKey.objects.filter(pk=key.pk).update(last_used_at=now, program=program)
