from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from allauth.socialaccount.models import SocialAccount
from django.urls import reverse
from django.utils.html import escape

from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import Role, User
from partstudio.platform.identity.roles import add_group_mapping, update_user
from tests.fake_oidc import FakeProvider, configure

LOGIN = "/accounts/oidc/authentik/login/"


@pytest.fixture
def provider(settings, db):
    with FakeProvider() as fake:
        configure(settings, fake)
        yield fake


def sign_in(client, query=""):
    start = client.post(LOGIN + query)
    back = requests.get(start.context["address"], allow_redirects=False, timeout=5)
    return client.get(back.headers["Location"])


def test_the_first_sign_in_creates_a_person_without_privileges(client, provider):
    assert sign_in(client)["Location"] == "/"
    user = User.objects.get()
    assert user.privileges == frozenset() and str(user) == "Ada Example"
    assert not user.has_usable_password()
    account = SocialAccount.objects.get(user=user)
    assert (account.provider, account.uid) == ("authentik", "person-1")


def test_a_page_leads_on_to_the_provider(client, provider):
    """A redirect would count as part of the form, and forms may only lead to PartStudio."""
    start = client.post(LOGIN)
    assert start.status_code == 200
    assert "form-action 'self'" in start["Content-Security-Policy"]
    address = start.context["address"]
    assert address.startswith(f"{provider.issuer}/authorize?") and "&" in address
    shown = start.content.decode()
    assert f'<meta http-equiv="refresh" content="0; url={escape(address)}">' in shown
    assert f'<a href="{escape(address)}">Continue with Authentik</a>' in shown


def test_somebody_can_choose_another_account(client, provider):
    """Otherwise the provider takes the account that is still signed in there."""
    page = client.get("/accounts/login/?next=/parts")
    other = page.context["oidc"]["other_url"]
    assert f'formaction="{escape(other)}">Use another account</button>' in page.content.decode()
    start = client.post(other, {"next": "/parts"})
    asked = parse_qs(urlsplit(start.context["address"]).query)
    assert (asked["prompt"], asked["max_age"]) == (["select_account"], ["10"])
    back = requests.get(start.context["address"], allow_redirects=False, timeout=5)
    assert client.get(back.headers["Location"])["Location"] == "/parts"
    client.logout()
    assert "max_age" not in client.post(LOGIN).context["address"]


def test_the_log_says_why_a_sign_in_failed(client, provider, caplog):
    provider.token_overrides = {"aud": "another-app"}
    sign_in(client)
    assert "OAuth2Error: Audience doesn't match" in caplog.text
    client.get(LOGIN + "callback/?code=code-0&state=forged")
    assert "belongs to no sign-in that was started in this browser" in caplog.text
    state = parse_qs(urlsplit(client.post(LOGIN).context["address"]).query)["state"][0]
    client.get(LOGIN + f"callback/?error=server_error&state={state}")
    assert "The provider answered: server_error" in caplog.text


def test_the_second_sign_in_finds_the_same_person_after_a_change(client, provider):
    sign_in(client)
    provider.person |= {"preferred_username": "renamed", "email": "new@example.com"}
    client.logout()
    sign_in(client)
    assert User.objects.get().email == "new@example.com"


def test_the_same_email_never_joins_an_existing_account(client, provider, make_user):
    existing = make_user("other", "user.manage", email="ada@example.com")
    provider.person |= {"email": "ada@example.com", "email_verified": True}
    sign_in(client)
    assert User.objects.count() == 2
    assert client.session["_auth_user_id"] != str(existing.pk)


def test_groups_give_and_remove_roles(client, provider, boss):
    add_group_mapping(boss, group="engineers", role=Role.objects.get(name="Engineer"))
    provider.person["groups"] = ["engineers", "unknown"]
    sign_in(client)
    user = User.objects.get(username="ada")
    assert "part.draft" in user.privileges
    assert AuditEvent.objects.latest("at").action == "user.groups_synced"
    provider.person["groups"] = []
    client.logout()
    sign_in(client)
    assert User.objects.get(pk=user.pk).privileges == frozenset()


def test_groups_only_in_the_id_token_work(client, provider, boss):
    """Entra ID sends groups in the ID token but not in the user information."""
    add_group_mapping(boss, group="0f-guid", role=Role.objects.get(name="Viewer"))
    provider.token_overrides["groups"] = ["0f-guid"]
    sign_in(client)
    assert "part.view" in User.objects.get(username="ada").privileges


@pytest.mark.parametrize(
    "wrong", [{"iss": "https://other.example"}, {"aud": "another-app"}, {"exp": 1}]
)
def test_a_token_for_someone_else_is_refused(client, provider, wrong):
    provider.token_overrides = wrong
    assert "Sign-in failed" in sign_in(client).content.decode()
    assert not User.objects.exists()


def test_a_forged_state_is_refused(client, provider):
    client.post(LOGIN)
    client.get(LOGIN + "callback/?code=code-0&state=forged")
    assert not User.objects.exists()


def test_a_disabled_person_loses_access_at_once_and_cannot_return(client, provider, boss):
    sign_in(client)
    user = User.objects.get(username="ada")
    update_user(boss, user, roles=[], active=False)
    assert client.get("/").status_code == 302
    assert sign_in(client)["Location"] == reverse("account_inactive")


def test_nobody_can_attach_another_identity(client, provider, make_user):
    client.force_login(make_user("other"))
    assert sign_in(client, "?process=connect").status_code == 403
    assert not SocialAccount.objects.exists()


def test_the_return_address_must_be_on_this_site(client, provider):
    assert sign_in(client, "?next=https://evil.example/")["Location"] == "/"
    client.logout()
    assert sign_in(client, "?next=/parts/1102-001")["Location"] == "/parts/1102-001"


def test_the_emergency_administrator(client, db):
    User.objects.create_superuser("rescue", password="a long enough password")
    data = {"login": "rescue", "password": "a long enough password"}
    assert client.post(reverse("account_login"), data)["Location"] == "/"


def test_guessing_passwords_is_limited(client, db):
    User.objects.create_superuser("rescue", password="a long enough password")
    for _ in range(12):
        client.post(reverse("account_login"), {"login": "rescue", "password": "wrong"})
    data = {"login": "rescue", "password": "a long enough password"}
    assert client.post(reverse("account_login"), data).status_code != 302


@pytest.mark.parametrize("path", ["signup", "password/reset", "email", "social"])
def test_self_service_pages_do_not_exist(client, db, path):
    assert client.get(f"/accounts/{path}/", follow=True).status_code == 404


def test_an_unreachable_provider_gives_a_readable_page(client, provider):
    provider.server.shutdown()
    provider.server.server_close()
    response = client.post(LOGIN)
    assert response.status_code == 503
    assert "Sign-in failed" in response.content.decode()
