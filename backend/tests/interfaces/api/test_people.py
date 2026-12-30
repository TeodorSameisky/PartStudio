"""The session, people and roles, AI clients, jobs and the audit log."""

import io

import pytest
from PIL import Image

from partstudio.core.context import working_through
from partstudio.platform.connections import rules
from partstudio.platform.connections.models import Connection
from partstudio.platform.identity.models import Role, User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.jobs.schedule import run
from tests import world
from tests.interfaces.api.client import Api
from tests.oauth_client import connect


def picture(size: tuple[int, int] = (800, 600), color: str = "teal") -> bytes:
    content = io.BytesIO()
    Image.new("RGB", size, color).save(content, "PNG")
    return content.getvalue()


def role(name: str) -> str:
    return str(Role.objects.get(name=name).pk)


# --- Session ---------------------------------------------------------------


def test_the_session_says_what_the_person_may_do(ada, nobody, settings) -> None:
    settings.COMMIT = "85b1701c"
    found = Api(ada).get("/session")
    assert found["person"] == {"id": str(ada.pk), "name": "ada", "picture": None}
    assert found["roles"] == ["role of ada"] and "part.draft" in found["privileges"]
    assert found["currency"] == "EUR" and found["ai_clients"] is True
    assert found["commit"] == "85b1701c"
    assert Api(nobody).get("/session")["privileges"] == []


def test_every_privilege_is_described(viewer) -> None:
    found = Api(viewer).get("/privileges")
    assert [one["code"] for one in found] == list(Privilege)
    assert all(one["label"] and one["area"] for one in found)


def test_own_picture(ada, viewer) -> None:
    person = Api(ada)
    found = person.upload(
        "/session/picture", picture(), name="me.png", field="picture", x=0.2, y=0.5, zoom=2
    )
    assert found["picture"] and person.get("/session")["person"] == found
    address = f"/people/{ada.pk}/picture"
    large, small = (Api(viewer).get(address, small=small) for small in ("false", "true"))
    assert large["Content-Type"] == "image/webp" and "immutable" in large["Cache-Control"]
    assert len(small.content) < len(large.content)
    refused = person.upload("/session/picture", b"text", name="me.png", field="picture", expect=422)
    assert refused["code"] == "invalid" and refused["detail"]
    wrong = person.upload("/session/picture", picture(), field="picture", zoom=9, expect=422)
    assert wrong["fields"] == {"zoom": ["Enter at most 4."]}
    person.delete("/session/picture")
    Api(viewer).get(address, expect=404)


# --- People and roles ------------------------------------------------------


def test_an_administrator_manages_people(ada, boss) -> None:
    person = Api(boss)
    found = person.get("/people", q="ada")
    assert found["total"] == 1 and found["items"][0]["username"] == "ada"
    assert found["items"][0]["roles"][0]["source"] == "manual"
    changed = person.put(
        f"/people/{ada.pk}", {"roles": [role("Viewer"), role("Engineer")], "active": True}
    )
    assert [one["name"] for one in changed["roles"]] == ["Engineer", "Viewer"]
    assert person.get(f"/people/{ada.pk}") == changed
    assert Api(ada).get("/session")["roles"] == ["Engineer", "Viewer"]
    person.put(f"/people/{ada.pk}", {"roles": [], "active": False})
    refused = person.put(f"/people/{boss.pk}", {"roles": [], "active": False}, expect=409)
    assert refused["code"] == "conflict"


def test_an_administrator_removes_a_picture(ada, boss) -> None:
    Api(ada).upload("/session/picture", picture(), name="me.png", field="picture")
    Api(boss).delete(f"/people/{ada.pk}/picture")
    Api(boss).get(f"/people/{ada.pk}/picture", expect=404)


def test_roles(ada, boss) -> None:
    person = Api(boss)
    made = person.post("/roles", {"name": "Buyer", "privileges": ["cost.view", "part.view"]})
    assert made["privileges"] == ["part.view", "cost.view"] and made["people"] == 0
    changed = person.put(f"/roles/{made['id']}", {"name": "Purchasing", "privileges": []})
    assert changed["name"] == "Purchasing" and changed["privileges"] == []
    assert person.get(f"/roles/{made['id']}") == changed
    assert "Purchasing" in [one["name"] for one in person.get("/roles")]
    twice = person.post("/roles", {"name": "Purchasing"}, expect=422)
    assert list(twice["fields"]) == ["name"]
    wrong = person.post("/roles", {"name": "X", "privileges": ["part.fly"]}, expect=422)
    assert list(wrong["fields"]) == ["privileges.0"]
    person.delete(f"/roles/{made['id']}")
    used = Role.objects.get(name="role of ada")
    assert person.delete(f"/roles/{used.pk}", expect=409)["code"] == "conflict"
    Api(ada).post("/roles", {"name": "Mine"}, expect=403)


def test_roles_of_groups(boss) -> None:
    person = Api(boss)
    made = person.post("/group-roles", {"group": "engineers", "role_id": role("Engineer")})
    assert made["role"] == "Engineer" and person.get("/group-roles") == [made]
    person.post("/group-roles", {"group": "engineers ", "role_id": role("Engineer")}, expect=409)
    person.delete(f"/group-roles/{made['id']}")
    assert person.get("/group-roles") == []


# --- AI clients ------------------------------------------------------------


def test_own_ai_clients(ada, ben, client) -> None:
    client.force_login(ada)
    connect(client, ada)
    found = Api(ada).get("/connections")
    assert found["address"] == "http://testserver/mcp" and found["sign_in_days"] > 0
    choice = {
        "code": "part.view",
        "label": "Parts, MPNs, symbols and footprints",
        "prepares": False,
    }
    assert found["possible"][0] == choice and len(found["possible"]) == 2
    (one,) = found["clients"]
    assert one["person"]["name"] == "ada" and one["privileges"] == ["part.view", "product.view"]
    assert one["it_may"] == "Read parts and products"
    address = f"/connections/{one['id']}"
    changed = Api(ada).put(address, {"privileges": ["part.view"]})
    assert changed["privileges"] == ["part.view"] and changed["id"] == one["id"]
    Api(ada).put(address, {"privileges": []}, expect=422)
    Api(ada).put(address, {"privileges": ["cost.view"]}, expect=403)  # not allowed for clients
    Api(ben).put(address, {"privileges": ["part.view"]}, expect=404)
    Api(ben).delete(address, expect=404)
    Api(ada).delete(address)
    assert not Connection.objects.exists()


def test_administrators_limit_ai_clients(ada, boss, client) -> None:
    client.force_login(ada)
    connect(client, ada)
    person = Api(boss)
    found = person.get("/ai-clients")
    prepares = [one["code"] for one in found["possible"] if one["prepares"]]
    assert prepares == ["part.draft", "source.draft", "cad.edit", "product.edit"]
    assert len(found["possible"]) == 7
    assert [one["person"]["name"] for one in found["clients"]] == ["ada"]
    assert person.put("/ai-clients", {"allowed": ["part.view"]})["allowed"] == ["part.view"]
    assert rules.allowed() == {"part.view"}
    person.put("/ai-clients", {"allowed": ["part.draft"]}, expect=422)  # it has to read them
    person.put("/ai-clients", {"allowed": ["part.view", "part.approve"]}, expect=403)
    person.delete(f"/connections/{found['clients'][0]['id']}")
    assert person.get("/ai-clients")["clients"] == []


# --- Jobs ------------------------------------------------------------------


def test_jobs_show_their_last_run(boss) -> None:
    run("pricing.expire")
    found = {one["name"]: one for one in Api(boss).get("/jobs")["jobs"]}
    assert found["pricing.expire"]["last"]["failed"] is False
    assert found["files.check"]["last"] is None
    assert Api(boss).post("/jobs/files.check/run") == {"requested": True}
    assert Api(boss).post("/jobs/files.check/run") == {"requested": False}
    Api(boss).post("/jobs/unknown/run", expect=404)


# --- Audit log -------------------------------------------------------------


@pytest.fixture
def changes(ada, ben, boss, resistors) -> None:
    part = world.approved_part(ada, ben, resistors, "Resistor")
    world.approve_it(ada, ben, world.change(ada, part, "Clearer", description="Thick film"))


def test_the_audit_log(changes, ada, boss) -> None:
    person = Api(boss)
    found = person.get("/audit-events", q="Thick film")
    entry = found["items"][-1]
    assert entry["person"]["name"] == "ada" and entry["reason"] == "Clearer"
    assert entry["link"] == "/parts/1102-001"
    assert {"name": "Description", "before": "Resistor", "after": "Thick film"} in entry["changes"]
    filters = person.get("/audit-filters")
    assert {"id": str(ada.pk), "name": "ada"} in filters["people"]
    assert "parts" in [area["code"] for area in filters["areas"]]
    by_ada = person.get("/audit-events", person=str(ada.pk), area="parts")
    assert {one["person_name"] for one in by_ada["items"]} == {"ada"}
    assert person.get("/audit-events", system="true")["total"] == 0
    assert person.get("/audit-events", last="2020-01-01")["items"] == []
    wrong = person.get("/audit-events", first="yesterday", expect=422)
    assert list(wrong["fields"]) == ["first"]


def test_what_was_done_through_an_ai_client(ada, boss, resistors) -> None:
    world.new_part(ada, resistors, "By hand")
    with working_through("Claude Code"):
        part = world.new_part(ada, resistors, "Resistor")
    (entry,) = Api(boss).get("/audit-events", ai="true")["items"]
    assert (entry["person"]["name"], entry["via"]) == ("ada", "Claude Code")
    everything = Api(boss).get("/audit-events", area="parts")["items"]
    assert [one["via"] for one in everything] == ["Claude Code", ""]
    (entry,) = Api(ada).get(f"/parts/{part.kpn}/history")["items"]
    assert entry["via"] == "Claude Code"


def test_links_only_go_where_the_person_may_go(changes, make_user) -> None:
    auditor = make_user("auditor", "audit.view")
    assert not any(one["link"] for one in Api(auditor).get("/audit-events")["items"])


def test_pages_of_the_audit_log(changes, boss) -> None:
    person = Api(boss)
    first = person.get("/audit-events", page_size=2)
    second = person.get("/audit-events", page_size=2, page=2)
    assert len(first["items"]) == 2 and first["total"] == second["total"] > 3
    assert not {one["id"] for one in first["items"]} & {one["id"] for one in second["items"]}
    assert person.get("/audit-events", page=999)["items"] == []


def test_deactivated_people_are_out_at_once(ada) -> None:
    person = Api(ada)
    person.get("/session")
    User.objects.filter(pk=ada.pk).update(is_active=False)
    person.get("/session", expect=401)
