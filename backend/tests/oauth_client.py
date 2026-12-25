"""Plays an AI client that signs a person in, as in the MCP specification."""

import base64
import hashlib
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qs, urlsplit

from django.test import Client
from django.urls import reverse

from partstudio.platform.identity.models import User

HERE = "http://testserver"
MCP = f"{HERE}/mcp"
BACK = "http://127.0.0.1:7777/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode()[:-1]
READ = ("part.view", "product.view")


def register(client: Client, **changes: Any) -> Any:
    data = {
        "client_name": "Test client",
        "redirect_uris": [BACK],
        "grant_types": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_method": "none",
        **changes,
    }
    return client.post(reverse("oauth2_provider:dcr-register"), data, "application/json")


def request_for(client_id: str, **changes: Any) -> dict[str, Any]:
    return {
        "client_id": client_id,
        "redirect_uri": BACK,
        "response_type": "code",
        "scope": "partstudio",
        "state": "s",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "resource": MCP,
        **changes,
    }


def authorize(
    client: Client, client_id: str, privileges: Iterable[str] = READ, **changes: Any
) -> Any:
    data = {**request_for(client_id, **changes), "privileges": list(privileges), "allow": "True"}
    return client.post(reverse("oauth2_provider:authorize"), data)


def exchange(client: Client, client_id: str, response: Any, **changes: Any) -> Any:
    assert "Location" in response, response.content.decode().split("<main")[-1]
    code = parse_qs(urlsplit(response["Location"]).query)["code"][0]
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "redirect_uri": BACK,
        "code_verifier": VERIFIER,
        **changes,
    }
    return client.post(reverse("oauth2_provider:token"), data)


def renew(client: Client, tokens: dict[str, str]) -> Any:
    data = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "client_id": tokens["client_id"],
    }
    return client.post(reverse("oauth2_provider:token"), data)


def connect(client: Client, user: User, privileges: Iterable[str] = READ) -> dict[str, str]:
    """The whole sign-in. Returns the tokens."""
    client.force_login(user)
    client_id = register(client).json()["client_id"]
    tokens = exchange(client, client_id, authorize(client, client_id, privileges)).json()
    client.logout()
    return {**tokens, "client_id": client_id}
