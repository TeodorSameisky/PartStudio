"""Every environment variable PartStudio reads, with its type and default.

A wrong or missing value stops the start with one message that lists all problems.
"""

import re
from typing import Literal, Self
from urllib.parse import urlsplit
from zoneinfo import available_timezones

from django.core.exceptions import ImproperlyConfigured
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from partstudio.core.money import CURRENCIES

THIS_COMPUTER = ("localhost", "127.0.0.1", "::1", "testserver")  # the last one is for tests


class Environment(BaseSettings):
    model_config = SettingsConfigDict(
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,  # a value can be a secret
        str_strip_whitespace=True,
    )

    # --- The installation
    base_url: str  # the public address, for example https://partstudio.example.com
    secret_key: SecretStr = Field(min_length=32)
    database_url: SecretStr
    debug: bool = False
    trusted_proxy_count: int = Field(default=0, ge=0, le=9)
    time_zone: str = "UTC"
    log_format: Literal["json", "text"] = "json"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # The commit that runs. Coolify gives it to every container by itself, but no longer does so
    # when compose.yaml names the variable: then Coolify makes one of its own, which is empty.
    source_commit: str = ""

    # --- Approval
    allow_self_approval: bool = False

    # --- Files
    storage_backend: Literal["s3", "azure", "folder"] = "s3"
    storage_folder: str = ""  # for STORAGE_BACKEND=folder, which is only for development
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: SecretStr = SecretStr("")
    s3_region: str = "us-east-1"
    azure_connection_string: SecretStr = SecretStr("")
    azure_container: str = ""

    # --- Sign-in
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: SecretStr = SecretStr("")
    # Part of the stored identity and of the callback address. Use a new ID for a new provider.
    oidc_provider_id: str = Field(default="authentik", pattern=r"^[a-z0-9_-]+$")
    oidc_provider_name: str = "Authentik"
    oidc_groups_claim: str = "groups"

    # --- AI clients
    mcp_enabled: bool = False
    mcp_sign_in_days: int = Field(default=7, ge=1, le=999)

    # --- KiCad
    kicad_version: int = Field(default=11, ge=11, le=99)
    kicad_sign_in_days: int = Field(default=30, ge=1, le=999)
    klc_except: str = ""  # rules of the KiCad Library Convention, such as S3.3 F5.4
    kicad_git_url: str = ""
    kicad_git_branch: str = Field(default="main", pattern=r"^[A-Za-z0-9][\w./-]*$")
    kicad_git_user: str = "partstudio"  # most hosts only look at the token
    kicad_git_token: SecretStr = SecretStr("")

    # --- Costs and distributor prices
    cost_currency: str = "EUR"
    exchange_rates_url: str = "https://api.frankfurter.dev"
    price_country: str = Field(default="DE", pattern=r"^[A-Za-z]{2}$")
    digikey_client_id: str = ""
    digikey_client_secret: SecretStr = SecretStr("")
    mouser_api_key: SecretStr = SecretStr("")
    farnell_api_key: SecretStr = SecretStr("")
    nexar_client_id: str = ""
    nexar_client_secret: SecretStr = SecretStr("")

    @field_validator("time_zone")
    @classmethod
    def _known_time_zone(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError("is not a time zone such as Europe/Berlin")
        return value

    @field_validator("cost_currency")
    @classmethod
    def _known_currency(cls, value: str) -> str:
        if value.upper() not in CURRENCIES:
            raise ValueError(f"must be one of {', '.join(CURRENCIES)}")
        return value.upper()

    @field_validator("exchange_rates_url")
    @classmethod
    def _rates_can_be_off(cls, value: str) -> str:
        return "" if value.lower() == "off" else value.rstrip("/")

    @field_validator("klc_except")
    @classmethod
    def _known_rules(cls, value: str) -> str:
        if not all(re.fullmatch(r"[GSF][0-9]\.[0-9]+", rule) for rule in value.split()):
            raise ValueError("must be rules such as S3.3 F5.4, with a space between them")
        return value

    @field_validator("kicad_git_url")
    @classmethod
    def _repository(cls, value: str) -> str:
        parts = urlsplit(value)
        if value and (parts.scheme != "https" or not parts.hostname or parts.username):
            raise ValueError(
                "must look like https://github.com/company/library.git, no token in it"
            )
        return value

    @field_validator("base_url", "oidc_issuer_url")
    @classmethod
    def _web_address(cls, value: str) -> str:
        parts = urlsplit(value)
        if value and (parts.scheme not in ("http", "https") or not parts.hostname):
            raise ValueError("must look like https://partstudio.example.com")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _fits_together(self) -> Self:
        problems = []
        if self.debug:
            # Its error pages show too much, and files in a folder are gone with the container.
            if self.host not in THIS_COMPUTER:
                problems.append("DEBUG must be off unless BASE_URL is on localhost")
        else:
            if not self.https:
                problems.append("BASE_URL must use https unless DEBUG is on")
            if self.oidc_issuer_url and not self.oidc_issuer_url.startswith("https://"):
                problems.append("OIDC_ISSUER_URL must use https unless DEBUG is on")
            if self.storage_backend == "folder":
                problems.append("STORAGE_BACKEND can only be folder if DEBUG is on")
        needed: list[str] = []
        if self.storage_backend == "s3":
            needed += ["s3_endpoint_url", "s3_bucket", "s3_access_key", "s3_secret_key"]
        if self.storage_backend == "azure":
            needed += ["azure_connection_string", "azure_container"]
        if self.oidc_issuer_url:
            needed += ["oidc_client_id", "oidc_client_secret"]
        problems += [f"{name.upper()} is required" for name in needed if not self.text(name)]
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def https(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or ""

    def text(self, name: str) -> str:
        value = getattr(self, name)
        return value.get_secret_value() if isinstance(value, SecretStr) else str(value)


def load() -> Environment:
    try:
        return Environment()
    except ValidationError as error:
        lines = []
        for problem in error.errors(include_input=False, include_url=False):
            name = ".".join(str(part) for part in problem["loc"]).upper()
            text = problem["msg"].removeprefix("Value error, ")
            lines.append(f"  {name}: {text}" if name else f"  {text}")
        raise ImproperlyConfigured(
            "These environment variables need attention (see .env.example):\n" + "\n".join(lines)
        ) from None
