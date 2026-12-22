import pytest
import requests
from allauth.socialaccount.models import SocialAccount
from django.urls import reverse

from accounts import services
from accounts.models import GroupMapping, Role, User
from tests.fake_oidc import FakeProvider, configure

LOGIN = "/accounts/oidc/authentik/login/"


@pytest.fixture
def provider(settings, db):
    with FakeProvider() as fake:
        configure(settings, fake)
        yield fake


def sign_in(client, query=""):
    start = client.post(LOGIN + query)
    assert start.status_code == 302
    back = requests.get(start["Location"], allow_redirects=False, timeout=5)
    return client.get(back.headers["Location"])


def test_first_sign_in_creates_a_user_without_privileges(client, provider):
    response = sign_in(client)
    assert response["Location"] == reverse("home")
    user = User.objects.get()
    assert user.privileges == frozenset()
    assert not user.has_usable_password()
    account = SocialAccount.objects.get(user=user)
    assert (account.provider, account.uid) == ("authentik", "person-1")
    assert "no privileges yet" in client.get("/", follow=True).content.decode()


def test_second_sign_in_finds_the_same_user_after_a_profile_change(client, provider):
    sign_in(client)
    provider.person |= {"preferred_username": "renamed", "email": "new@example.com"}
    client.logout()
    sign_in(client)
    assert User.objects.get().email == "new@example.com"


def test_same_email_never_joins_an_existing_account(client, provider, make_user):
    existing = make_user("boss", "user.manage", email="ada@example.com")
    provider.person |= {"email": "ada@example.com", "email_verified": True}
    sign_in(client)
    assert User.objects.count() == 2
    assert client.get("/").wsgi_request.user != existing


def test_groups_give_and_remove_roles(client, provider, manager):
    services.add_group_mapping(manager, group="engineers", role=Role.objects.get(name="Engineer"))
    provider.person["groups"] = ["engineers", "unknown"]
    sign_in(client)
    user = User.objects.get(username="ada")
    assert "part.draft" in user.privileges
    provider.person["groups"] = []
    client.logout()
    sign_in(client)
    assert User.objects.get(pk=user.pk).privileges == frozenset()


def test_groups_only_in_the_id_token_work(client, provider, manager):
    """Entra ID sends groups in the ID token but not in the user information."""
    services.add_group_mapping(manager, group="0f-guid", role=Role.objects.get(name="Viewer"))
    provider.token_overrides["groups"] = ["0f-guid"]
    sign_in(client)
    assert "part.view" in User.objects.get(username="ada").privileges


def test_group_sync_keeps_manual_roles(client, provider, manager):
    sign_in(client)
    user = User.objects.get(username="ada")
    services.update_user(manager, user, roles=[Role.objects.get(name="Viewer")], active=True)
    client.logout()
    sign_in(client)
    assert "part.view" in User.objects.get(pk=user.pk).privileges
    assert GroupMapping.objects.count() == 0


@pytest.mark.parametrize(
    "wrong", [{"iss": "https://other.example"}, {"aud": "another-app"}, {"exp": 1}]
)
def test_token_for_someone_else_is_rejected(client, provider, wrong):
    provider.token_overrides = wrong
    assert "Sign-in failed" in sign_in(client).content.decode()
    assert not User.objects.exists()


def test_forged_state_is_rejected(client, provider):
    client.post(LOGIN)
    client.get(LOGIN + "callback/?code=code-0&state=forged")
    assert not User.objects.exists()


def test_disabled_user_loses_access_at_once_and_cannot_return(client, provider, manager):
    sign_in(client)
    user = User.objects.get(username="ada")
    services.update_user(manager, user, roles=[], active=False)
    assert client.get("/").status_code == 302
    assert sign_in(client)["Location"] == reverse("account_inactive")


def test_signed_in_user_cannot_attach_another_identity(client, provider, make_user):
    client.force_login(make_user("boss"))
    response = sign_in(client, "?process=connect")
    assert response.status_code == 403
    assert not SocialAccount.objects.exists()


def test_return_address_must_be_on_this_site(client, provider):
    assert sign_in(client, "?next=https://evil.example/")["Location"] == reverse("home")


def test_emergency_administrator(client, db):
    User.objects.create_superuser("rescue", password="a long enough password")
    data = {"login": "rescue", "password": "a long enough password"}
    assert client.post(reverse("account_login"), data)["Location"] == reverse("home")
    assert client.get(reverse("user_list")).status_code == 200


def test_password_guessing_is_limited(client, db):
    User.objects.create_superuser("rescue", password="a long enough password")
    for _ in range(12):
        client.post(reverse("account_login"), {"login": "rescue", "password": "wrong"})
    data = {"login": "rescue", "password": "a long enough password"}
    assert client.post(reverse("account_login"), data).status_code != 302


@pytest.mark.parametrize("path", ["signup", "password/reset", "email", "social"])
def test_self_service_pages_do_not_exist(client, db, path):
    assert client.get(f"/accounts/{path}/", follow=True).status_code == 404


def test_unreachable_provider_gives_a_readable_page(client, provider):
    provider.server.shutdown()
    provider.server.server_close()
    response = client.post(LOGIN)
    assert response.status_code == 503
    assert "Sign-in failed" in response.content.decode()
