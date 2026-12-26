"""KiCad on the computer of an engineer."""

from dataclasses import dataclass, field
from typing import Any

import pytest
from django.test import Client
from django.utils import timezone

from partstudio.platform.connections.tool_keys import create_key

KICAD = "KiCad/11.0.1 (Windows 11 Pro, 64-bit Edition;64 bit;64-bit) KiCad/Dec 19 2026"


@dataclass
class Kicad:
    key: str
    client: Client = field(default_factory=Client)

    def get(self, path: str, *, expect: int = 200, scheme: str = "Token", **headers: str) -> Any:
        sent = {"Authorization": f"{scheme} {self.key}", "User-Agent": KICAD, **headers}
        response = self.client.get(path, headers=sent)
        assert response.status_code == expect, (response.status_code, response.content[:500])
        return response.json() if "json" in response["Content-Type"] else response


@pytest.fixture
def kicad(ada):
    """With the key of Ada, who signed in today."""
    ada.last_login = timezone.now()
    ada.save()
    return Kicad(create_key(ada, "Laptop")[1])
