"""Rules for connecting AI clients. A client never gets more than its user has."""

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, Grant, RefreshToken, clear_expired

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from connections.models import AllowedPrivilege, Connection, ConnectionPrivilege

# Everything the tools can use. Approvals and administration are never possible.
POSSIBLE = (Privilege.PART_VIEW, Privilege.PRODUCT_VIEW, Privilege.COST_VIEW)
UNUSED_AFTER = timedelta(days=30)


def allowed():
    stored = AllowedPrivilege.objects.values_list("privilege", flat=True)
    return frozenset(stored) & {privilege.value for privilege in POSSIBLE}


def _known(privileges):
    wanted = set(privileges)
    if not wanted <= {privilege.value for privilege in POSSIBLE}:
        raise PermissionDenied("AI clients can never get this privilege.")
    return wanted


def grantable(user):
    """What this user can give a client now, in a fixed order."""
    usable = allowed() & user.privileges
    return [privilege for privilege in POSSIBLE if privilege.value in usable]


def _granted(connection):
    return sorted(connection.granted.values_list("privilege", flat=True))


def _state(connection):
    return {"client": connection.name, "privileges": _granted(connection)}


@transaction.atomic
def connect(user, application, name, privileges):
    """Create the connection, or change what an existing one may see."""
    wanted = _known(privileges)
    if not wanted:
        raise ValidationError("Choose at least one thing the client may see.")
    if not wanted <= {privilege.value for privilege in grantable(user)}:
        raise PermissionDenied("A client cannot get this privilege.")
    connection, created = Connection.objects.get_or_create(
        user=user, application=application, defaults={"name": name[:255]}
    )
    connection = Connection.objects.select_for_update().get(pk=connection.pk)
    before = None if created else _state(connection)
    connection.granted.exclude(privilege__in=wanted).delete()
    ConnectionPrivilege.objects.bulk_create(
        [ConnectionPrivilege(connection=connection, privilege=p) for p in sorted(wanted)],
        ignore_conflicts=True,
    )
    after = _state(connection)
    if before != after:
        action = "connection.created" if created else "connection.changed"
        record(user, action, connection, before=before, after=after)
    return connection


@transaction.atomic
def disconnect(actor, connection):
    """Works at once: the client's next request is refused."""
    if connection.user_id != actor.pk:
        require(actor, Privilege.USER_MANAGE)
    connection = Connection.objects.select_for_update().get(pk=connection.pk)
    record(actor, "connection.removed", connection, before=_state(connection))
    theirs = {"user": connection.user_id, "application": connection.application_id}
    for model in (Grant, RefreshToken, AccessToken):
        model.objects.filter(**theirs).delete()
    connection.delete()


@transaction.atomic
def set_allowed(actor, privileges):
    require(actor, Privilege.USER_MANAGE)
    wanted = _known(privileges)
    before = sorted(allowed())
    AllowedPrivilege.objects.exclude(privilege__in=wanted).delete()
    AllowedPrivilege.objects.bulk_create(
        [AllowedPrivilege(privilege=p) for p in sorted(wanted)], ignore_conflicts=True
    )
    after = sorted(wanted)
    if before != after:
        record(
            actor,
            "connection.policy_changed",
            AllowedPrivilege(pk=1),
            before={"allowed": before},
            after={"allowed": after},
        )


def tidy():
    """Delete expired tokens and clients that registered but were never connected."""
    clear_expired()
    Application.objects.exclude(registration_source=Application.RegistrationSource.MANUAL).filter(
        connections=None, updated__lt=timezone.now() - UNUSED_AFTER
    ).delete()
