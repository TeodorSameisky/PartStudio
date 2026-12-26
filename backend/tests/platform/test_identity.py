from pathlib import Path

import pytest
from django.db import DatabaseError, transaction

import partstudio
from partstudio.core.errors import Conflict, Denied, Invalid
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.access import people_with, require
from partstudio.platform.identity.models import GroupMapping, Role, User
from partstudio.platform.identity.privileges import AREAS, Privilege, area_of
from partstudio.platform.identity.roles import (
    add_group_mapping,
    delete_group_mapping,
    delete_role,
    save_role,
    sync_group_roles,
    update_user,
)

VIEW, DRAFT = Privilege.PART_VIEW, Privilege.PART_DRAFT


def again(user: User) -> User:
    """As the next request sees the person, because privileges are read once per request."""
    return User.objects.get(pk=user.pk)


def new_role(actor, name, *privileges):
    return save_role(actor, name=name, description="", privileges=privileges)


def test_starting_roles_exist(db):
    names = {"Viewer", "Engineer", "Librarian", "Approver", "Administrator"}
    assert set(Role.objects.values_list("name", flat=True)) == names
    administrator = Role.objects.get(name="Administrator")
    assert administrator.granted.filter(privilege="user.manage").exists()


def test_who_works_on_parts_also_works_on_their_cad_data(db):
    cad = {"cad.edit", "cad.approve", "cad.download"}
    given = {
        role.name: set(role.granted.values_list("privilege", flat=True)) & cad
        for role in Role.objects.all()
    }
    assert given["Engineer"] == given["Librarian"] == {"cad.edit", "cad.download"}
    assert given["Approver"] == {"cad.approve", "cad.download"}
    assert given["Viewer"] == given["Administrator"] == set()


def test_every_privilege_guards_something():
    folder = Path(partstudio.__file__).parent
    code = "".join(
        path.read_text(encoding="utf-8")
        for path in folder.rglob("*.py")
        if "migrations" not in path.parts
    )
    assert [one for one in Privilege if f"Privilege.{one.name}" not in code] == []


def test_every_privilege_has_an_area():
    assert {area_of(privilege) for privilege in Privilege} == set(AREAS.values())


def test_a_role_gives_privileges_until_it_loses_them(boss, nobody):
    role = new_role(boss, "Tester", VIEW, DRAFT)
    update_user(boss, nobody, roles=[role], active=True)
    assert again(nobody).privileges == {"part.view", "part.draft"}
    require(again(nobody), DRAFT)
    assert list(people_with(DRAFT)) == [boss, nobody] or set(people_with(DRAFT)) == {boss, nobody}

    save_role(boss, role, name="Tester", description="Looks only", privileges=[VIEW])
    with pytest.raises(Denied, match="Create and edit part drafts"):
        require(again(nobody), DRAFT)
    changed, assigned, created = AuditEvent.objects.exclude(entity_label="1102 Resistors")[:3]
    assert [event.action for event in (created, assigned, changed)] == [
        "role.created",
        "user.changed",
        "role.changed",
    ]
    # Only what changed is stored.
    assert assigned.before == {"roles": []} and assigned.after == {"roles": ["Tester"]}
    assert set(changed.before) == {"description", "privileges"}


def test_saving_a_role_without_a_change_records_nothing(boss):
    role = new_role(boss, "Tester", VIEW)
    save_role(boss, role, name=" Tester ", description="", privileges=[VIEW])
    assert AuditEvent.objects.count() == 1


def test_role_names_are_unique(boss):
    with pytest.raises(Invalid) as error:
        new_role(boss, "Viewer")
    assert list(error.value.fields) == ["name"]


def test_only_administrators_manage_access(ada, viewer):
    role = Role.objects.get(name="Viewer")
    for call in (
        lambda: new_role(ada, "x"),
        lambda: delete_role(ada, role),
        lambda: update_user(ada, viewer, roles=[role], active=True),
        lambda: add_group_mapping(ada, group="g", role=role),
    ):
        with pytest.raises(Denied):
            call()


def test_only_unused_roles_can_be_deleted(boss, nobody):
    role = new_role(boss, "Tester", VIEW)
    update_user(boss, nobody, roles=[role], active=True)
    with pytest.raises(Conflict, match="still assigned"):
        delete_role(boss, role)
    update_user(boss, nobody, roles=[], active=True)
    mapping = add_group_mapping(boss, group="testers", role=role)
    with pytest.raises(Conflict, match="still assigned"):
        delete_role(boss, role)
    delete_group_mapping(boss, mapping)
    delete_role(boss, role)
    assert not Role.objects.filter(pk=role.pk).exists()


def test_nobody_can_lock_themselves_out(boss):
    with pytest.raises(Conflict, match="your own account"):
        update_user(boss, boss, roles=[], active=False)


def test_the_emergency_administrator_is_protected(boss, make_user):
    rescue = make_user("rescue", is_superuser=True)
    assert rescue.privileges == set(Privilege.values)
    with pytest.raises(Denied, match="emergency"):
        update_user(boss, rescue, roles=[], active=False)


def test_a_disabled_account_has_no_privileges(boss, ada):
    roles = Role.objects.filter(assignments__user=ada)
    update_user(boss, ada, roles=roles, active=False)
    assert again(ada).privileges == frozenset()
    assert ada not in people_with(VIEW)


def test_groups_replace_only_the_roles_from_groups(boss, nobody):
    engineer, viewer = Role.objects.get(name="Engineer"), Role.objects.get(name="Viewer")
    add_group_mapping(boss, group="engineers", role=engineer)
    update_user(boss, nobody, roles=[viewer], active=True)

    sync_group_roles(nobody, ["engineers", "unknown"])
    assert "part.draft" in again(nobody).privileges
    event = AuditEvent.objects.latest("at")
    assert (event.actor, event.actor_label) == (None, "System")
    assert event.after == {"roles": ["Engineer (group)", "Viewer"]}

    sync_group_roles(nobody, [])
    assert "part.draft" not in again(nobody).privileges
    assert "part.view" in again(nobody).privileges


def test_a_group_can_have_several_roles_but_each_once(boss):
    role = Role.objects.get(name="Viewer")
    add_group_mapping(boss, group="staff", role=role)
    add_group_mapping(boss, group="staff", role=Role.objects.get(name="Engineer"))
    with pytest.raises(Invalid):
        add_group_mapping(boss, group=" staff ", role=role)
    assert GroupMapping.objects.count() == 2


def test_a_person_can_be_limited(ada):
    limited = ada.limited_to({"part.view", "user.manage"})
    assert limited == ada
    assert limited.privileges == {"part.view"}  # never more than the person has
    assert ada.may(DRAFT) and not limited.may(DRAFT)


def test_the_database_knows_nobody_twice(ada):
    with pytest.raises(DatabaseError), transaction.atomic():
        User.objects.create_user("ada")
