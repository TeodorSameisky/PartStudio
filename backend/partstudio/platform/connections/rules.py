"""Rules for programs that sign in. None of them ever gets more than its user has.

People choose what an AI client may read and prepare, within what administrators allow. KiCad always
gets the library and nothing else, so there is nothing to choose.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import QuerySet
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


@dataclass(frozen=True)
class Choice:
    """Something that people can let an AI client do."""

    privilege: Privilege
    name: str
    short: str  # in a list of what a client may do
    needs: Privilege | None = None  # whoever prepares something has to see it first

    @property
    def prepares(self) -> bool:
        return self.needs is not None


# Everything that the tools of AI clients can use. They write drafts and proposals. Approvals,
# administration and whatever counts at once are never possible: a person decides about
# everything that a client has prepared.
READING = (
    Choice(Privilege.PART_VIEW, "Parts, MPNs, symbols and footprints", "parts"),
    Choice(Privilege.PRODUCT_VIEW, "Products, PCBs and BOMs", "products"),
    Choice(Privilege.COST_VIEW, "Offers, price lists and BOM costs", "costs"),
)
PREPARING = (
    Choice(Privilege.PART_DRAFT, "Parts and their values", "parts", Privilege.PART_VIEW),
    Choice(
        Privilege.SOURCE_DRAFT, "MPNs, and which parts may use them", "MPNs", Privilege.PART_VIEW
    ),
    Choice(Privilege.CAD_EDIT, "Symbols and footprints of parts", "CAD data", Privilege.PART_VIEW),
    Choice(Privilege.PRODUCT_EDIT, "PCB revisions and their BOMs", "PCBs", Privilege.PRODUCT_VIEW),
)
POSSIBLE = (*READING, *PREPARING)
LIBRARY = (Privilege.PART_VIEW, Privilege.CAD_DOWNLOAD)  # what KiCad needs
UNUSED_AFTER = timedelta(days=30)


def is_kicad(application: Application) -> bool:
    return bool(application.client_id == settings.KICAD_CLIENT)


def ai_clients() -> QuerySet[Connection]:
    return Connection.objects.exclude(application__client_id=settings.KICAD_CLIENT)


def kicad_panels() -> QuerySet[Connection]:
    """At most one for each person, for KiCad on all of their computers."""
    return Connection.objects.filter(application__client_id=settings.KICAD_CLIENT)


def allowed() -> frozenset[str]:
    stored = AllowedPrivilege.objects.values_list("privilege", flat=True)
    return frozenset(stored) & {choice.privilege for choice in POSSIBLE}


def grantable(user: User) -> list[Choice]:
    """What this person can give an AI client now, in a fixed order."""
    usable = allowed() & user.privileges
    return [one for one in POSSIBLE if {one.privilege, one.needs or one.privilege} <= usable]


def in_words(privileges: Collection[str]) -> str:
    """For example: Read parts and products, prepare MPNs."""
    found = []
    for verb, choices in (("read", READING), ("prepare", PREPARING)):
        if words := [one.short for one in choices if one.privilege in privileges]:
            *most, last = words
            found.append(f"{verb} {f'{", ".join(most)} and {last}' if most else last}")
    text = ", ".join(found)
    return text[:1].upper() + text[1:]


def _check_readable(wanted: Collection[str]) -> None:
    names = {one.privilege: one.name for one in READING}
    for one in PREPARING:
        if one.privilege in wanted and one.needs and one.needs not in wanted:
            raise Invalid(
                f"To prepare “{one.name}”, a client also has to read “{names[one.needs]}”."
            )


def _event(application: Application, what: str) -> str:
    return f"{'kicad_panel' if is_kicad(application) else 'connection'}.{what}"


def _labels(privileges: Iterable[str]) -> list[str]:
    return [Privilege(code).label for code in sorted(privileges)]


def _state(connection: Connection) -> dict[str, Any]:
    granted = connection.granted.values_list("privilege", flat=True)
    return {"client": connection.name, "it_may": _labels(granted)}


@transaction.atomic
def connect(
    user: User, application: Application, name: str, privileges: Iterable[Privilege]
) -> Connection:
    """Connect an AI client, or change what it may do."""
    wanted = {privilege.value for privilege in privileges}
    if not wanted:
        raise Invalid("Choose at least one thing the client may read.")
    if not wanted <= {choice.privilege.value for choice in grantable(user)}:
        raise Denied("A client cannot get this privilege.")
    _check_readable(wanted)
    return _connect(user, application, name, wanted)


@transaction.atomic
def connect_kicad(user: User, application: Application) -> Connection:
    for privilege in LIBRARY:
        require(user, privilege)
    return _connect(user, application, "KiCad", {privilege.value for privilege in LIBRARY})


def _connect(user: User, application: Application, name: str, wanted: set[str]) -> Connection:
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
        record(user, _event(application, "created"), connection, after=after)
    else:
        record_change(user, _event(application, "changed"), connection, before, after)
    return connection


@transaction.atomic
def disconnect(actor: User, connection: Connection) -> None:
    """Works at once: the client's next request is refused."""
    if connection.user_id != actor.pk:
        require(actor, Privilege.USER_MANAGE)
    connection = lock(connection)
    event = _event(connection.application, "removed")
    record(actor, event, connection, before=_state(connection))
    theirs = {"user": connection.user_id, "application": connection.application_id}
    for model in (Grant, RefreshToken, AccessToken):
        model.objects.filter(**theirs).delete()
    connection.delete()


@transaction.atomic
def set_allowed(actor: User, privileges: Iterable[Privilege]) -> None:
    """Applies to every connection at once."""
    require(actor, Privilege.USER_MANAGE)
    wanted = {privilege.value for privilege in privileges}
    if not wanted <= {choice.privilege.value for choice in POSSIBLE}:
        raise Denied("AI clients can never get this privilege.")
    _check_readable(wanted)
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
