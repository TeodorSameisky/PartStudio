"""Everything that KiCad asks for needs the key of a computer."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse

from partstudio.interfaces.eda.kicad.urls import urlpatterns
from partstudio.platform.connections.models import ToolKey

START = "/kicad/library/v1/"
UNKNOWN = "ps_" + "x" * 43


def address(pattern):
    """With something in every place of it."""
    given = {"key": UNKNOWN, "part_id": uuid4(), "category": "1102", "version": "2026.1.1"}
    return reverse(pattern.name, kwargs={key: given[key] for key in pattern.pattern.converters})


@pytest.mark.parametrize("pattern", urlpatterns, ids=lambda pattern: pattern.name)
def test_nothing_is_open(client, ada, pattern):
    path = address(pattern)
    answer = client.get(path)
    assert (answer.status_code, answer["WWW-Authenticate"]) == (401, "Token")
    assert client.get(path, headers={"Authorization": f"Token {UNKNOWN}"}).status_code == 401
    client.force_login(ada)  # a signed-in person uses the pages of the app
    assert client.get(path).status_code == 401


def test_a_paused_key_says_how_to_go_on(kicad, ada):
    ada.last_login -= timedelta(days=31)
    ada.save()
    answer = kicad.get(START, expect=403)
    assert answer.content.decode() == "Sign in to PartStudio once, and this key works again."


def test_a_key_opens_nothing_else(kicad):
    headers = {"Authorization": f"Token {kicad.key}"}
    assert kicad.client.post(START, headers=headers).status_code == 405
    assert kicad.client.get("/api/v1/parts", headers=headers).status_code == 401
    assert kicad.client.post("/mcp", headers=headers).status_code == 401
    kicad.get(START, scheme="Bearer", expect=401)


def test_people_see_which_program_uses_a_key(kicad):
    kicad.client.get(f"/kicad/{kicad.key}/PartStudio.kicad_httplib")  # still the setup
    assert ToolKey.objects.get().last_used_at is None
    kicad.get(START)
    assert ToolKey.objects.get().program == "KiCad 11.0.1"
    kicad.client.get(f"/kicad/{kicad.key}/repository.json", headers={"User-Agent": "curl/8.9"})
    assert ToolKey.objects.get().program == "Another program"


def test_answers_are_not_kept_on_the_way(kicad):
    answer = kicad.client.get(START, headers={"Authorization": f"Token {kicad.key}"})
    assert "no-store" in answer["Cache-Control"] and "private" in answer["Cache-Control"]
