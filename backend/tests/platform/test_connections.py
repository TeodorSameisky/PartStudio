import pytest
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, RefreshToken

from partstudio.core.errors import Denied, Invalid
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.connections.models import AllowedPrivilege, Connection
from partstudio.platform.connections.rules import (
    READING,
    allowed,
    connect,
    disconnect,
    grantable,
    in_words,
    set_allowed,
)
from partstudio.platform.connections.tokens import caller_of
from partstudio.platform.identity.models import RoleAssignment
from partstudio.platform.identity.privileges import Privilege

PART, PRODUCT, COST = (choice.privilege for choice in READING)
DRAFTS, MPNS = Privilege.PART_DRAFT, Privilege.SOURCE_DRAFT


def can_give(person):
    return [choice.privilege for choice in grantable(person)]


@pytest.fixture
def application(db):
    return Application.objects.create(
        name="Client",
        client_type="public",
        authorization_grant_type="authorization-code",
        redirect_uris="http://127.0.0.1/",
    )


@pytest.fixture
def token(ada, application, settings):
    """A valid token of a connection that may see parts and products."""
    ada.last_login = timezone.now()
    ada.save()
    connect(ada, application, "Client", [PART, PRODUCT])
    AccessToken.objects.create(
        user=ada,
        application=application,
        token="secret-token",
        expires=timezone.now() + timezone.timedelta(hours=1),
        scope=settings.MCP_SCOPE,
        resource=[settings.MCP_URL],
    )
    return "Bearer secret-token"


def test_everything_counts_on_every_call(ada, token):
    assert caller_of(token).user.privileges == {"part.view", "product.view"}
    AllowedPrivilege.objects.filter(privilege="product.view").delete()
    assert caller_of(token).user.privileges == {"part.view"}
    RoleAssignment.objects.filter(user=ada).delete()
    assert caller_of(token).user.privileges == frozenset()
    ada.is_active = False
    ada.save()
    assert caller_of(token) is None


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer wrong", "Basic secret-token"])
def test_other_headers_mean_nobody(token, header):
    assert caller_of(header) is None


def test_a_connection_can_be_limited_and_ended(ada, application, token):
    connection = connect(ada, application, "Client", [PART])
    assert caller_of(token).user.privileges == {"part.view"}
    event = AuditEvent.objects.filter(action="connection.changed").get()
    assert event.after == {"it_may": ["View parts"]}
    disconnect(ada, connection)
    assert caller_of(token) is None
    assert not AccessToken.objects.exists() and not RefreshToken.objects.exists()


def test_a_token_does_not_survive_a_new_connection(ada, application, token):
    """Disconnected and connected again: only the new tokens count."""
    Connection.objects.all().delete()
    connect(ada, application, "Client", [PART])
    assert caller_of(token) is None


def test_only_the_person_and_administrators_can_disconnect(ada, ben, boss, application):
    connection = connect(ada, application, "Client", [PART])
    with pytest.raises(Denied):
        disconnect(ben, connection)
    disconnect(boss, connection)
    assert not Connection.objects.exists()


def test_a_client_never_gets_more_than_its_person(ada, viewer, application):
    assert allowed() == {"part.view", "product.view"}  # prices need a decision first
    assert can_give(ada) == [PART, PRODUCT]
    for person, privileges in ((ada, [COST]), (ada, [Privilege.PART_APPROVE]), (viewer, [COST])):
        with pytest.raises(Denied):
            connect(person, application, "x", privileges)
    with pytest.raises(Invalid):
        connect(ada, application, "x", [])


def test_whoever_prepares_something_has_to_see_it(ada, boss, viewer, application):
    with pytest.raises(Invalid, match="also has to read “Parts, MPNs"):
        set_allowed(boss, [DRAFTS])
    set_allowed(boss, [PART, PRODUCT, DRAFTS])
    assert can_give(ada) == [PART, PRODUCT, DRAFTS] and can_give(viewer) == [PART, PRODUCT]
    with pytest.raises(Invalid, match="also has to read"):
        connect(ada, application, "x", [PRODUCT, DRAFTS])
    connect(ada, application, "x", [PART, DRAFTS])
    AllowedPrivilege.objects.filter(privilege=PART).delete()
    assert can_give(ada) == [PRODUCT]  # a draft alone could not be read


def test_what_a_client_may_do_in_words():
    assert in_words([PART]) == "Read parts"
    assert in_words([PART, PRODUCT, COST]) == "Read parts, products and costs"
    assert in_words([DRAFTS, PART, MPNS]) == "Read parts, prepare parts and MPNs"
    assert in_words([]) == ""


def test_administrators_set_the_limit(ada, boss):
    set_allowed(boss, [PART, COST])
    assert allowed() == {"part.view", "cost.view"}
    assert can_give(ada) == [PART, COST]
    set_allowed(boss, [COST, PART])  # no change, no entry
    assert AuditEvent.objects.filter(action="connection_policy.changed").count() == 1
    with pytest.raises(Denied, match="never"):
        set_allowed(boss, [Privilege.PART_APPROVE])
    with pytest.raises(Denied):
        set_allowed(ada, [PART])
