"""Signing in with a password and a security key, from the registration to a lost key."""

import json

import pytest
from django.core.management import CommandError, call_command

from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import User
from partstudio.platform.identity.security_keys import keys_of
from tests.interfaces.api.client import Api
from tests.software_key import ORIGIN, SoftwareKey

PASSWORD = "a long enough password"
KEYS = "/session/security-keys"
LOGIN = "/accounts/login/"
KEY_STEP = "/accounts/login/key/"


@pytest.fixture(autouse=True)
def address(settings):
    settings.BASE_URL = ORIGIN  # browsers allow security keys only on https


@pytest.fixture
def rescue(db):
    return User.objects.create_superuser("rescue", password=PASSWORD)


@pytest.fixture
def api(rescue):
    """The emergency administrator in an open session."""
    return Api(rescue)


def add_key(api, name="YubiKey"):
    key = SoftwareKey()
    options = api.post(f"{KEYS}/options", {"password": PASSWORD})
    api.post(KEYS, {"name": name, "credential": key.register(options)})
    return key


def enter_password(client, query="", password=PASSWORD):
    return client.post(LOGIN + query, {"login": "rescue", "password": password})


def what_the_page_asks(client):
    return client.get(KEY_STEP).context["js_data"]["request_options"]["publicKey"]


def send(client, answer):
    return client.post(KEY_STEP, {"credential": json.dumps(answer)})


def signed_in(client):
    return client.get("/api/v1/session").status_code == 200


# --- Signing in ------------------------------------------------------------


def test_with_a_key_the_password_alone_opens_nothing(client, api):
    add_key(api)
    assert enter_password(client)["Location"] == KEY_STEP
    assert not signed_in(client)
    for path in ("/", "/parts", "/oauth/authorize/?client_id=1"):
        assert client.get(path)["Location"].startswith(LOGIN)


def test_password_and_key_lead_to_the_page_that_was_asked_for(client, api, rescue):
    key = add_key(api)
    enter_password(client, "?next=/parts/1102-001")
    answer = key.sign_in(what_the_page_asks(client))
    assert send(client, answer)["Location"] == "/parts/1102-001"
    assert signed_in(client)
    assert keys_of(rescue).get().last_used_at is not None


def test_each_of_several_keys_works(client, api):
    for key in [add_key(api, "On my key ring"), add_key(api, "In the safe")]:
        enter_password(client)
        send(client, key.sign_in(what_the_page_asks(client)))
        assert signed_in(client)
        client.logout()


def test_signing_in_leaves_nothing_in_the_browser_but_the_session(client, api):
    key = add_key(api)
    enter_password(client)
    send(client, key.sign_in(what_the_page_asks(client)))
    assert signed_in(client)
    assert set(client.cookies) == {"csrftoken", "sessionid"}


def test_the_key_without_the_password_is_not_asked_for(client, api):
    add_key(api)
    assert client.get(KEY_STEP)["Location"] == LOGIN
    enter_password(client, password="wrong")
    assert client.get(KEY_STEP)["Location"] == LOGIN


def unknown_key(key, options):
    return SoftwareKey().sign_in(options)


def copied_name(key, options):
    """Another key that claims to be the registered one."""
    other = SoftwareKey()
    other.id = key.id
    return other.sign_in(options)


def imitated_page(key, options):
    """The person touched the key on a page that only looks like PartStudio."""
    return key.sign_in(options, origin="https://testserver.example.com")


def older_question(key, options):
    return key.sign_in({**options, "challenge": "A" * 43})


@pytest.mark.parametrize("wrong", [unknown_key, copied_name, imitated_page, older_question])
def test_other_answers_are_refused(client, api, wrong):
    key = add_key(api)
    enter_password(client)
    response = send(client, wrong(key, what_the_page_asks(client)))
    assert "was not accepted" in response.content.decode()
    assert not signed_in(client)


def test_an_answer_works_only_once(client, api):
    key = add_key(api)
    enter_password(client)
    answer = key.sign_in(what_the_page_asks(client))
    send(client, answer)
    client.logout()
    enter_password(client)
    assert send(client, answer).status_code == 200
    assert not signed_in(client)


def test_the_key_of_another_administrator_is_refused(client, api):
    add_key(api)
    second = User.objects.create_superuser("second", password=PASSWORD)
    other = add_key(Api(second))
    enter_password(client)
    send(client, other.sign_in(what_the_page_asks(client)))
    assert not signed_in(client)


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "no json",
        "[]",
        "{}",
        '"text"',
        '{"response": {}}',
        '{"id": "abc"}',
        '{"id": 5, "rawId": 5, "response": 5}',
        '{"id": "abc", "rawId": "abc", "type": "public-key", "response": "text"}',
    ],
)
def test_a_damaged_answer_is_refused(client, api, answer):
    add_key(api)
    enter_password(client)
    assert client.post(KEY_STEP, {"credential": answer}).status_code == 200
    assert client.post(KEY_STEP, {"code": "123456"}).status_code == 200
    assert not signed_in(client)


def test_the_second_step_can_be_cancelled(client, api):
    add_key(api)
    enter_password(client)
    assert client.get(LOGIN)["Location"] == KEY_STEP
    client.post("/accounts/logout/")
    assert client.get(LOGIN).status_code == 200
    assert client.get(KEY_STEP)["Location"] == LOGIN


# --- Adding and removing keys ----------------------------------------------


def test_a_key_is_registered_with_a_name(api):
    assert api.get(KEYS) == []
    add_key(api, "In the safe")
    (key,) = api.get(KEYS)
    assert key["name"] == "In the safe" and key["last_used_at"] is None
    event = AuditEvent.objects.latest("at")
    assert (event.action, event.actor_label) == ("user.security_key_added", "rescue")
    assert event.after == {"security_key": "In the safe"}


def test_the_browser_asks_for_a_key_that_is_not_part_of_the_computer(api):
    first = add_key(api)
    options = api.post(f"{KEYS}/options", {"password": PASSWORD})
    assert options["rp"] == {"id": "testserver", "name": "PartStudio"}
    assert options["authenticatorSelection"]["authenticatorAttachment"] == "cross-platform"
    assert options["authenticatorSelection"]["userVerification"] == "discouraged"
    known = SoftwareKey().register(options) | {"id": options["excludeCredentials"][0]["id"]}
    assert known["id"] == first.register(options)["id"]  # so the same key is not added twice


def test_only_the_emergency_administrator_has_keys(boss):
    refused = Api(boss).post(f"{KEYS}/options", {"password": "anything"}, expect=403)
    assert "emergency administrator" in refused["detail"]


def test_an_open_session_alone_changes_nothing(api, rescue):
    refused = api.post(f"{KEYS}/options", {"password": "wrong"}, expect=422)
    assert refused["fields"] == {"password": ["This password is not correct."]}
    options = {"rp": {"id": "testserver"}, "challenge": "A" * 43}
    credential = SoftwareKey().register(options)
    api.post(KEYS, {"name": "Mine", "credential": credential}, expect=409)
    assert not keys_of(rescue).exists()

    add_key(api)
    path = f"{KEYS}/{keys_of(rescue).get().pk}/remove"
    refused = api.post(path, {"password": "wrong"}, expect=422)
    assert refused["fields"] == {"password": ["This password is not correct."]}
    assert keys_of(rescue).exists()


@pytest.mark.parametrize("place", ["options", "remove", "sign-in"])
def test_guessing_the_password_is_limited_everywhere(client, api, rescue, place):
    add_key(api)
    path = {
        "options": f"{KEYS}/options",
        "remove": f"{KEYS}/{keys_of(rescue).get().pk}/remove",
    }
    for _ in range(5):
        if place == "sign-in":
            enter_password(client, password="wrong")
        else:
            api.post(path[place], {"password": "wrong"}, expect=422)
    for one in path.values():
        assert "wait" in api.post(one, {"password": PASSWORD}, expect=409)["detail"]
    assert enter_password(client).status_code == 200  # not even the page for the key


def test_a_registration_answers_the_question_of_this_session(api, rescue):
    options = api.post(f"{KEYS}/options", {"password": PASSWORD})
    key = SoftwareKey()
    for wrong in (
        key.register({**options, "challenge": "A" * 43}),
        key.register(options, origin="https://testserver.example.com"),
        key.register({**options, "rp": {"id": "example.com"}}),
        {name: part for name, part in key.register(options).items() if name != "rawId"},
        {},
    ):
        refused = api.post(KEYS, {"name": "Mine", "credential": wrong}, expect=422)
        assert "not accepted" in refused["detail"]
    right = {"name": "Mine", "credential": key.register(options)}
    api.post(KEYS, right)
    api.post(KEYS, right, expect=422)
    assert keys_of(rescue).count() == 1


def test_a_registration_has_to_be_finished_soon(api, settings):
    options = api.post(f"{KEYS}/options", {"password": PASSWORD})
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = 0
    body = {"name": "Mine", "credential": SoftwareKey().register(options)}
    assert "too long" in api.post(KEYS, body, expect=409)["detail"]


def test_an_empty_name_is_no_reason_to_touch_the_key_again(api):
    add_key(api, "  ")
    assert api.get(KEYS)[0]["name"] == "Security key"


def test_after_the_last_key_the_password_is_enough_again(client, api, rescue):
    add_key(api)
    key = keys_of(rescue).get()
    api.post(f"{KEYS}/{key.pk}/remove", {"password": PASSWORD})
    event = AuditEvent.objects.latest("at")
    assert (event.action, event.actor_label) == ("user.security_key_removed", "rescue")
    assert event.before == {"security_key": "YubiKey"}
    assert enter_password(client)["Location"] == "/"
    assert signed_in(client)


def test_a_new_password_ends_open_sessions_and_keeps_the_keys(client, api, rescue):
    key = add_key(api)
    enter_password(client)
    send(client, key.sign_in(what_the_page_asks(client)))
    assert signed_in(client)
    rescue.set_password("another long password")
    rescue.save()
    assert not signed_in(client)
    assert keys_of(rescue).exists()


def test_nobody_removes_the_key_of_somebody_else(api, rescue):
    add_key(api)
    second = Api(User.objects.create_superuser("second", password=PASSWORD))
    path = f"{KEYS}/{keys_of(rescue).get().pk}/remove"
    second.post(path, {"password": PASSWORD}, expect=404)
    assert keys_of(rescue).exists()


# --- Lost keys -------------------------------------------------------------


@pytest.mark.parametrize("page", [LOGIN, KEY_STEP])
def test_whoever_waits_with_a_lost_key_gets_in_once_it_is_removed(client, api, page):
    add_key(api)
    enter_password(client)
    call_command("remove_security_keys", "rescue")
    assert client.get(page, follow=True).redirect_chain[-1] == (LOGIN, 302)
    assert enter_password(client)["Location"] == "/"
    assert signed_in(client)


def test_lost_keys_are_removed_on_the_server(client, api, rescue, capsys):
    add_key(api, "On my key ring")
    add_key(api, "In the safe")
    call_command("remove_security_keys", "rescue")
    assert "Removed 2 security keys" in capsys.readouterr().out
    removed = AuditEvent.objects.filter(action="user.security_key_removed")
    assert {event.actor_label for event in removed} == {"System"}
    assert enter_password(client)["Location"] == "/"


@pytest.mark.parametrize(
    ("username", "text"), [("nobody", "no account"), ("rescue", "no security")]
)
def test_the_command_says_when_there_is_nothing_to_remove(rescue, username, text):
    with pytest.raises(CommandError, match=text):
        call_command("remove_security_keys", username)
