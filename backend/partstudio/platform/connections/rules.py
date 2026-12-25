"""Rules for connecting AI clients. A client never gets more than its user has."""

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, Grant, RefreshToken, clear_expired

from partstudio.core.errors import Denied, Invalid
from partstudio.core.models import lock
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.connections.models import (
    AllowedPrivilege,
    Connection,
    ConnectionPrivilege,
)
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

# Everything the tools can use. Approvals and administration are never possible.
POSSIBLE = (Privilege.PART_VIEW, Privilege.PRODUCT_VIEW, Privilege.COST_VIEW)
UNUSED_AFTER = timedelta(days=30)


def allowed() -> frozenset[str]:
    stored = AllowedPrivilege.objects.values_list("privilege", flat=True)
    return frozenset(stored) & {privilege.value for privilege in POSSIBLE}


def grantable(user: User) -> list[Privilege]:
    """What this person can give a client now, in a fixed order."""
    usable = allowed() & user.privileges
    return [privilege for privilege in POSSIBLE if privilege.value in usable]


def _labels(privileges: Iterable[str]) -> list[str]:
    return [Privilege(code).label for code in sorted(privileges)]


def _state(connection: Connection) -> dict[str, Any]:
    granted = connection.granted.values_list("privilege", flat=True)
    return {"client": connection.name, "it_may": _labels(granted)}


@transaction.atomic
def connect(
    user: User, application: Application, name: str, privileges: Iterable[Privilege]
) -> Connection:
    """Create the connection, or change what an existing one may see."""
    wanted = {privilege.value for privilege in privileges}
    if not wanted:
        raise Invalid("Choose at least one thing the client may see.")
    if not wanted <= {privilege.value for privilege in grantable(user)}:
        raise Denied("A client cannot get this privilege.")
    connection, created = Connection.objects.get_or_create(
        user=user, application=application, defaults={"name": name[:255]}
    )
    connection = lock(connection)
    before = _state(connection)
    connection.granted.exclude(privilege__in=wanted).delete()
    ConnectionPrivilege.objects.bulk_create(
        [ConnectionPrivilege(connection=connection, privilege=code) for code in sorted(wanted)],
        ignore_conflicts=True,
    )
    after = _state(connection)
    if created:
        record(user, "connection.created", connection, after=after)
    else:
        record_change(user, "connection.changed", connection, before, after)
    return connection


@transaction.atomic
def disconnect(actor: User, connection: Connection) -> None:
    """Works at once: the client's next request is refused."""
    if connection.user_id != actor.pk:
        require(actor, Privilege.USER_MANAGE)
    connection = lock(connection)
    record(actor, "connection.removed", connection, before=_state(connection))
    theirs = {"user": connection.user_id, "application": connection.application_id}
    for model in (Grant, RefreshToken, AccessToken):
        model.objects.filter(**theirs).delete()
    connection.delete()


@transaction.atomic
def set_allowed(actor: User, privileges: Iterable[Privilege]) -> None:
    """Applies to every connection at once."""
    require(actor, Privilege.USER_MANAGE)
    wanted = {privilege.value for privilege in privileges}
    if not wanted <= {privilege.value for privilege in POSSIBLE}:
        raise Denied("AI clients can never get this privilege.")
    before = {"allowed": _labels(allowed())}
    AllowedPrivilege.objects.exclude(privilege__in=wanted).delete()
    AllowedPrivilege.objects.bulk_create(
        [AllowedPrivilege(privilege=code) for code in sorted(wanted)], ignore_conflicts=True
    )
    policy = AllowedPrivilege(pk=1)  # the log speaks about the rules as a whole
    after = {"allowed": _labels(wanted)}
    record_change(actor, "connection_policy.changed", policy, before, after)


def tidy() -> int:
    """Delete expired tokens and clients that registered but were never connected."""
    clear_expired()
    unused = Application.objects.exclude(
        registration_source=Application.RegistrationSource.MANUAL
    ).filter(connections=None, updated__lt=timezone.now() - UNUSED_AFTER)
    return unused.delete()[0]
