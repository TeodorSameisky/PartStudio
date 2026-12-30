"""A server with wrong settings must not start, and must say what is wrong."""

import re

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from pydantic import SecretStr

from partstudio.config.env import Environment, load

GOOD = {
    "BASE_URL": "https://partstudio.example.com",
    "SECRET_KEY": "s" * 50,
    "DATABASE_URL": "postgres://u:p@db/partstudio",
    "S3_ENDPOINT_URL": "http://storage:9000",
    "S3_BUCKET": "partstudio",
    "S3_ACCESS_KEY": "key",
    "S3_SECRET_KEY": "very-secret",
}


@pytest.fixture
def environment(monkeypatch):
    """Exactly these variables, on top of a complete example."""
    for name in Environment.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)

    def use(**changes):
        for name, value in {**GOOD, **changes}.items():
            monkeypatch.setenv(name, value)
        return load()

    return use


def test_the_defaults_fit_a_production_server(environment):
    env = environment()
    assert not env.debug and env.https and env.host == "partstudio.example.com"
    assert not env.allow_self_approval and not env.mcp_enabled
    assert (env.log_format, env.cost_currency, env.storage_backend) == ("json", "EUR", "s3")


def test_empty_values_count_as_missing(environment):
    env = environment(OIDC_ISSUER_URL="", PRICE_COUNTRY="")
    assert env.oidc_issuer_url == "" and env.price_country == "DE"


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"SECRET_KEY": "short"}, "SECRET_KEY"),
        ({"BASE_URL": "http://partstudio.example.com"}, "BASE_URL must use https"),
        ({"BASE_URL": "partstudio"}, "BASE_URL"),
        ({"S3_BUCKET": ""}, "S3_BUCKET is required"),
        ({"STORAGE_BACKEND": "folder"}, "only be folder if DEBUG"),
        ({"STORAGE_BACKEND": "azure"}, "AZURE_CONNECTION_STRING is required"),
        ({"OIDC_ISSUER_URL": "https://id.example.com"}, "OIDC_CLIENT_ID is required"),
        ({"OIDC_ISSUER_URL": "http://id.example.com"}, "OIDC_ISSUER_URL must use https"),
        ({"TIME_ZONE": "Berlin"}, "TIME_ZONE"),
        ({"COST_CURRENCY": "XXX"}, "COST_CURRENCY"),
        ({"MCP_SIGN_IN_DAYS": "0"}, "MCP_SIGN_IN_DAYS"),
        ({"KLC_EXCEPT": "S3.3, F5"}, "must be rules such as S3.3 F5.4"),
        ({"KICAD_VERSION": "10"}, "KICAD_VERSION"),
        ({"KICAD_GIT_URL": "git@github.com:company/library.git"}, "must look like https://"),
        ({"KICAD_GIT_URL": "https://me:token@github.com/company/library.git"}, "no token in it"),
        ({"KICAD_GIT_BRANCH": "--force"}, "KICAD_GIT_BRANCH"),
        ({"DEBUG": "perhaps"}, "DEBUG"),
        ({"DEBUG": "true", "STORAGE_BACKEND": "folder"}, "DEBUG must be off"),
        ({"DEBUG": "true", "BASE_URL": "http://plm"}, "DEBUG must be off"),
    ],
)
def test_problems_are_named(environment, changes, problem):
    with pytest.raises(ImproperlyConfigured, match=problem):
        environment(**changes)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_local_work_needs_no_https_and_no_storage(environment, host):
    env = environment(DEBUG="true", BASE_URL=f"http://{host}:5173", STORAGE_BACKEND="folder")
    assert env.debug and not env.https


def test_all_problems_are_listed_at_once_and_no_secret_is_shown(environment):
    with pytest.raises(ImproperlyConfigured) as error:
        environment(SECRET_KEY="my-short-secret", TIME_ZONE="Berlin", LOG_LEVEL="LOUD")
    text = str(error.value)
    assert "SECRET_KEY" in text and "TIME_ZONE" in text and "LOG_LEVEL" in text
    assert "my-short-secret" not in text and error.value.__cause__ is None


def test_addresses_and_codes_are_tidied(environment):
    env = environment(
        BASE_URL="https://partstudio.example.com/",
        COST_CURRENCY="usd",
        EXCHANGE_RATES_URL="OFF",
    )
    assert env.base_url == "https://partstudio.example.com"
    assert (env.cost_currency, env.exchange_rates_url) == ("USD", "")


def test_the_example_explains_every_variable():
    text = (settings.PROJECT_DIR / ".env.example").read_text(encoding="utf-8")
    assert set(re.findall(r"^([A-Z0-9_]+)=", text, re.MULTILINE)) == {
        name.upper() for name in Environment.model_fields
    }


def test_the_containers_get_every_variable_with_its_default():
    text = (settings.PROJECT_DIR / "compose.yaml").read_text(encoding="utf-8")
    passed = dict(re.findall(r"^    ([A-Z0-9_]+): \$\{\1:([^}]*)\}$", text, re.MULTILINE))
    assert passed.pop("TRUSTED_PROXY_COUNT") == "-1"  # Coolify has one
    fields = dict(Environment.model_fields)
    # The last three are never there. Coolify only passes on the commit if no file names it.
    for name in ("trusted_proxy_count", "debug", "storage_folder", "source_commit"):
        del fields[name]
    assert passed == {
        name.upper(): "?" if field.is_required() else f"-{shown(field.default)}"
        for name, field in fields.items()
    }


def shown(value):
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    return str(value).lower() if isinstance(value, bool) else str(value)
