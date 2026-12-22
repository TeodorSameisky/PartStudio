import re
from datetime import timedelta

import pytest
from django.apps import apps
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from accounts import services
from accounts.models import Role, User
from audit.models import AuditEvent, record
from audit.present import PAGES as ITEM_PAGES
from audit.search import AREAS

PAGES = ["user_list", "role_list", "role_new", "group_mappings", "audit_log"]


@pytest.mark.parametrize("name", ["home", *PAGES])
def test_pages_need_sign_in(client, db, name):
    response = client.get(reverse(name))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("account_login"))


@pytest.mark.parametrize("name", PAGES)
def test_pages_need_a_privilege(client, make_user, name):
    client.force_login(make_user("viewer", "part.view"))
    assert client.get(reverse(name)).status_code == 403


@pytest.mark.parametrize("name", PAGES)
def test_pages_open_with_the_privilege(client, make_user, name):
    client.force_login(make_user("boss", "user.manage", "audit.view"))
    assert client.get(reverse(name)).status_code == 200


def test_starting_roles_exist(db):
    names = {"Viewer", "Engineer", "Librarian", "Approver", "Administrator"}
    assert set(Role.objects.values_list("name", flat=True)) == names


def test_configure_a_role_and_assign_it(client, manager, make_user):
    client.force_login(manager)
    client.post(
        reverse("role_new"),
        {"name": "Tester", "description": "", "privileges": ["part.view", "cad.view"]},
    )
    role, person = Role.objects.get(name="Tester"), make_user("ada")
    client.post(reverse("user_edit", args=[person.pk]), {"active": "on", "roles": [role.pk]})
    assert User.objects.get(pk=person.pk).privileges == {"part.view", "cad.view"}

    client.post(reverse("role_edit", args=[role.pk]), {"name": "Tester", "privileges": []})
    assert User.objects.get(pk=person.pk).privileges == frozenset()
    actions = list(AuditEvent.objects.order_by("at").values_list("action", "actor_label"))
    assert actions == [
        ("role.created", "manager"),
        ("user.changed", "manager"),
        ("role.changed", "manager"),
    ]


def test_unknown_privilege_is_refused(client, manager):
    client.force_login(manager)
    client.post(reverse("role_new"), {"name": "Odd", "privileges": ["everything"]})
    assert not Role.objects.filter(name="Odd").exists()


def test_services_check_privileges_themselves(make_user):
    nobody, role = make_user("nobody"), Role.objects.get(name="Viewer")
    for call in (
        lambda: services.save_role(nobody, name="x", description="", privileges=[]),
        lambda: services.delete_role(nobody, role),
        lambda: services.update_user(nobody, nobody, roles=[role], active=True),
        lambda: services.add_group_mapping(nobody, group="g", role=role),
    ):
        with pytest.raises(PermissionDenied):
            call()


def test_used_role_cannot_be_deleted(manager):
    with pytest.raises(ValidationError):
        services.delete_role(manager, manager.assignments.get().role)


def test_unused_role_can_be_deleted(client, manager):
    client.force_login(manager)
    role = Role.objects.get(name="Viewer")
    client.post(reverse("role_delete", args=[role.pk]))
    assert not Role.objects.filter(pk=role.pk).exists()


def test_nobody_can_disable_themselves(manager):
    with pytest.raises(ValidationError):
        services.update_user(manager, manager, roles=[], active=False)


def test_emergency_administrator_is_protected(manager, make_user):
    rescue = make_user("rescue", is_superuser=True)
    with pytest.raises(PermissionDenied):
        services.update_user(manager, rescue, roles=[], active=False)


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_auditevent SET action = 'x'", "DELETE FROM audit_auditevent"]
)
def test_database_refuses_to_change_the_audit_log(manager, sql):
    services.save_role(manager, name="New", description="", privileges=[])
    with pytest.raises(DatabaseError, match="cannot be changed"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(sql)
    assert AuditEvent.objects.count() == 1


def test_health_pages_need_no_sign_in(client, db):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz", headers={"host": "127.0.0.1"}).status_code == 200


def test_not_ready_while_migrations_are_pending(client, db, monkeypatch):
    plan = "django.db.migrations.executor.MigrationExecutor.migration_plan"
    monkeypatch.setattr(plan, lambda *args: ["pending"])
    assert client.get("/readyz").status_code == 503


def test_audit_log_filters(client, make_user):
    ada, ben = make_user("ada", "audit.view"), make_user("ben")
    record(ada, "role.changed", ada, before={"color": "red", "size": "M"}, after={"size": "XXL"})
    record(ben, "user.changed", ben, before={"kept": "same"}, after={"kept": "same"}, reason="50%")
    record(None, "user.groups_synced", ben, after={"unit_name": "kΩ"})
    client.force_login(ada)

    def found(**query):
        page = client.get(reverse("audit_log"), query)
        return [event.action for event in page.context["page"]]

    assert found() == ["user.groups_synced", "user.changed", "role.changed"]
    assert found(user=str(ben.pk)) == ["user.changed"]
    assert found(user="system") == ["user.groups_synced"]
    assert len(found(user="nonsense")) == 3
    # Words may stand in different places: the action, the change and the reason.
    assert found(q="ROLE xxl") == ["role.changed"]
    assert found(q="unit kω") == ["user.groups_synced"]
    assert found(q="50%") == ["user.changed"]
    assert found(q="red", user=str(ben.pk)) == []
    assert found(q="same") == []  # it did not change, so the page does not show it
    assert found(area="access", q="kω") == ["user.groups_synced"] and found(area="parts") == []
    today = timezone.localdate()
    assert len(found(**{"from": today.isoformat(), "to": today.isoformat()})) == 3
    assert found(to=(today - timedelta(days=1)).isoformat()) == []
    assert len(found(to="2026-02-31")) == 3 and len(found(to="9999-12-31")) == 3
    assert "No entries match" in client.get(reverse("audit_log"), {"q": "zz"}).content.decode()


def test_audit_log_links_only_to_pages_the_reader_may_open(client, make_user):
    reader = make_user("reader", "audit.view")
    admin = make_user("admin", "audit.view", "user.manage")
    record(admin, "user.changed", reader, before={"active": True}, after={"active": False})
    link = f'href="{reverse("user_edit", args=[reader.pk])}"'
    for person, linked in ((reader, False), (admin, True)):
        client.force_login(person)
        page = client.get(reverse("audit_log")).content.decode()
        assert "Today" in page and (link in page) is linked


def test_every_kind_of_item_belongs_to_an_area():
    ours = {"accounts", "parts", "sources", "products", "costs", "prices", "connections"}
    for _, kinds in AREAS.values():
        for kind in set(kinds) - {"products.family"}:  # only in old events
            assert apps.get_model(kind)._meta.app_label in ours
    listed = {kind for _, kinds in AREAS.values() for kind in kinds}
    assert set(ITEM_PAGES) <= listed


def test_audit_log_shows_only_what_changed(client, make_user):
    admin = make_user("admin", "user.manage", "audit.view")
    role = services.save_role(admin, name="Tester", description="Old", privileges=["part.view"])
    services.save_role(
        admin, role=role, name="Tester", description="New", privileges=["part.view", "cad.view"]
    )
    changes = sorted(AuditEvent.objects.first().changes)
    assert changes == [
        ("description", "Old", "New"),
        ("privileges", "", "added View CAD data"),
    ]
    client.force_login(admin)
    page = client.get(reverse("audit_log")).content.decode()
    assert "<del>Old</del> <ins>New</ins>" in page


def test_user_page_offers_every_role_and_keeps_the_ticked_ones(client, manager, make_user):
    person = make_user("ada", "part.view")
    client.force_login(manager)
    url = reverse("user_edit", args=[person.pk])
    page = client.get(url).content.decode()
    boxes = re.findall(
        r'<input type="checkbox" name="roles" value="([^"]+)"[^>]*?( checked)?>', page
    )
    assert len(boxes) == Role.objects.count()
    ticked = [value for value, checked in boxes if checked]
    client.post(url, {"active": "on", "roles": ticked})
    assert User.objects.get(pk=person.pk).privileges == {"part.view"}


def test_the_start_page_is_the_work_or_the_account(client, make_user):
    client.force_login(make_user("ada", "part.view"))
    assert client.get(reverse("home"))["Location"] == reverse("review_list")
    client.force_login(make_user("new"))
    assert client.get(reverse("home"))["Location"] == reverse("account")


def test_roles_are_in_alphabetical_order(client, make_user):
    client.force_login(make_user("admin", "user.manage"))
    names = [role.name for role in client.get(reverse("role_list")).context["roles"]]
    assert names == sorted(names) and len(names) > 3
