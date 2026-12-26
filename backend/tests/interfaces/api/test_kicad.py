"""The pages for connecting a computer with KiCad."""

import pytest
from django.test import Client
from django.utils import timezone

from partstudio.domain.cad.packages import build_package
from partstudio.platform.connections.models import Connection, ToolKey
from partstudio.platform.jobs.schedule import run
from tests import world
from tests.interfaces.api.client import Api
from tests.oauth_client import connect_kicad


@pytest.fixture
def engineer(ada):
    ada.last_login = timezone.now()
    ada.save()
    return ada


def test_what_a_person_sees(engineer, ben, part):
    person = Api(engineer)
    empty = person.get("/kicad")
    assert (empty["parts"], empty["package"], empty["computers"]) == (0, None, [])
    assert (empty["version"], empty["sign_in_days"]) == (11, 30)
    world.cad_for(engineer, ben, part)
    package = build_package()
    found = person.get("/kicad")
    assert found["parts"] == 1
    assert found["package"]["version"] == package.version
    assert (found["package"]["symbols"], found["package"]["footprints"]) == (1, 1)


def test_connecting_a_computer(engineer, settings):
    person = Api(engineer)
    made = person.post("/kicad/computers", {"name": "Laptop"}, expect=201)
    assert made["computer"]["name"] == "Laptop" and made["computer"]["last_used_at"] is None
    for address in (made["settings_file"], made["repository"]):
        assert address.startswith(f"{settings.BASE_URL}/kicad/ps_")
        # KiCad has no session, only this address.
        assert Client().get(address.removeprefix(settings.BASE_URL)).status_code == 200
    [listed] = person.get("/kicad")["computers"]
    assert listed["id"] == made["computer"]["id"] and listed["last_used_at"]
    assert "ps_" not in str(person.get("/kicad"))


def test_a_name_is_needed_and_can_be_used_once(engineer):
    person = Api(engineer)
    person.post("/kicad/computers", {"name": "Laptop"})
    empty = person.post("/kicad/computers", {"name": " "}, expect=422)
    assert empty["fields"]["name"]
    twice = person.post("/kicad/computers", {"name": "LAPTOP"}, expect=422)
    assert twice["detail"] == "You already have a computer with this name."


def test_people_disconnect_their_own_computers(engineer, ben, boss):
    made = Api(engineer).post("/kicad/computers", {"name": "Laptop"})
    path = f"/kicad/computers/{made['computer']['id']}"
    Api(ben).delete(path, expect=404)
    Api(engineer).delete(path)
    assert not ToolKey.objects.exists()
    again = Api(engineer).post("/kicad/computers", {"name": "Laptop"})
    Api(boss).delete(f"/kicad/computers/{again['computer']['id']}")
    assert not ToolKey.objects.exists()


def test_only_for_people_who_may_use_the_library(viewer):
    Api(viewer).get("/kicad", expect=403)
    Api(viewer).post("/kicad/computers", {"name": "Laptop"}, expect=403)


def test_who_uses_the_panel(engineer, ben, boss, settings):
    person = Api(engineer)
    before = person.get("/kicad")
    assert (before["address"], before["panel"]) == (settings.BASE_URL, None)
    connect_kicad(Client(), engineer)
    panel = person.get("/kicad")["panel"]
    assert panel["person"]["name"] == str(engineer) and panel["last_used_at"] is None
    # It is no AI client, and nobody sees that of somebody else.
    assert person.get("/connections")["clients"] == []
    assert Api(ben).get("/kicad")["panel"] is None
    assert Api(boss).get("/kicad/administration")["panels"] == [panel]
    Api(ben).delete(f"/connections/{panel['id']}", expect=404)
    person.delete(f"/connections/{panel['id']}")
    assert person.get("/kicad")["panel"] is None and not Connection.objects.exists()


def test_what_administrators_see(engineer, ben, boss, part, settings):
    Api(engineer).get("/kicad/administration", expect=403)
    Api(engineer).post("/kicad/computers", {"name": "Laptop"})
    world.cad_for(engineer, ben, part)
    run("cad.package")
    settings.KICAD_GIT_URL = ""
    found = Api(boss).get("/kicad/administration")
    assert [one["name"] for one in found["computers"]] == ["Laptop"]
    assert found["computers"][0]["person"]["name"] == str(engineer)
    assert found["git"] is None and found["worker_running"] is False
    [job] = found["jobs"]
    assert (
        job["last"]["message"]
        == f"Version {found['package']['version']} with 1 symbols and 1 footprints"
    )
    settings.KICAD_GIT_URL = "https://git.example.com/library.git"
    found = Api(boss).get("/kicad/administration")
    assert found["git"] == {"address": settings.KICAD_GIT_URL, "branch": "main"}
    assert [job["name"] for job in found["jobs"]] == ["cad.package", "cad.git"]
