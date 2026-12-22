import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from audit.models import AuditEvent
from parts import services
from parts.models import Category, Part, PartRevision

State = PartRevision.State
ENGINEER = ["part.view", "part.draft", "part.submit"]


@pytest.fixture
def people(make_user):
    return {
        "ada": make_user("ada", *ENGINEER),
        "ben": make_user("ben", *ENGINEER, "part.approve"),
        "cleo": make_user("cleo", "part.view", "part.approve"),
    }


@pytest.fixture
def part(people):
    category = Category.objects.create(code="1102", name="Resistors")
    return services.create_part(people["ada"], category, description="10k 0603")


def latest(part):
    return PartRevision.objects.filter(part=part).first()


def approved(people, part):
    revision = services.submit(people["ada"], latest(part), latest(part).version)
    return services.approve(people["cleo"], revision, revision.version)


def test_part_becomes_approved(people, part):
    assert part.current is None
    revision = approved(people, part)
    part.refresh_from_db()
    assert part.current == revision
    assert (revision.state, revision.decided_by) == (State.APPROVED, people["cleo"])


def test_approved_content_stays_until_the_next_approval(people, part):
    first = approved(people, part)
    draft = services.start_revision(people["ada"], part, change_reason="Tighter tolerance")
    draft = services.edit_draft(
        people["ada"], draft, draft.version, description="10k 0603 1%", notes=""
    )
    part.refresh_from_db()
    assert (part.current, part.current.description) == (first, "10k 0603")
    approved(people, part)
    part.refresh_from_db()
    assert (part.current.revision, part.current.description) == (2, "10k 0603 1%")


def test_nobody_approves_their_own_work(people, part, settings):
    draft = latest(part)
    draft = services.edit_draft(people["ben"], draft, draft.version, description="x", notes="")
    revision = services.submit(people["ada"], draft, draft.version)
    with pytest.raises(PermissionDenied):
        services.approve(people["ben"], revision, revision.version)
    settings.ALLOW_SELF_APPROVAL = True
    assert services.approve(people["ben"], revision, revision.version).state == State.APPROVED


def test_return_for_changes(people, part):
    revision = services.submit(people["ada"], latest(part), 1)
    with pytest.raises(ValidationError):
        services.return_for_changes(people["cleo"], revision, revision.version, note=" ")
    returned = services.return_for_changes(people["cleo"], revision, revision.version, note="Why?")
    assert (returned.state, returned.decision_note) == (State.DRAFT, "Why?")


def test_outdated_actions_are_refused(people, part):
    seen = latest(part)
    services.edit_draft(people["ada"], seen, seen.version, description="new", notes="")
    for call in (
        lambda: services.edit_draft(people["ben"], seen, seen.version, description="y", notes=""),
        lambda: services.submit(people["ada"], seen, seen.version),
        lambda: services.withdraw(people["ada"], seen, seen.version, note="x"),
    ):
        with pytest.raises(services.Outdated):
            call()
    assert latest(part).description == "new"


def test_approver_cannot_approve_content_they_did_not_see(people, part):
    seen = services.submit(people["ada"], latest(part), 1)
    back = services.return_for_changes(people["cleo"], seen, seen.version, note="Fix")
    again = services.edit_draft(people["ada"], back, back.version, description="other", notes="")
    services.submit(people["ada"], again, again.version)
    with pytest.raises(services.Outdated):
        services.approve(people["cleo"], seen, seen.version)


def test_draft_cannot_be_approved_directly(people, part):
    with pytest.raises(services.Outdated):
        services.approve(people["cleo"], latest(part), 1)


def test_only_one_open_revision(people, part):
    with pytest.raises(ValidationError, match="open revision"):
        services.start_revision(people["ada"], part, change_reason="Again")


def test_withdrawn_part_keeps_its_number_and_can_continue(people, part):
    with pytest.raises(ValidationError, match="why"):
        services.withdraw(people["ada"], latest(part), 1, note=" ")
    services.withdraw(people["ada"], latest(part), 1, note="Not needed")
    revision = services.start_revision(people["ada"], part, change_reason="Needed after all")
    assert (revision.revision, revision.description) == (2, "10k 0603")


@pytest.mark.parametrize(
    "sql",
    ["UPDATE parts_partrevision SET description = 'x'", "DELETE FROM parts_partrevision"],
)
def test_database_protects_approved_revisions(people, part, sql):
    approved(people, part)
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


def test_history_is_audited(people, part):
    approved(people, part)
    events = AuditEvent.objects.order_by("at").values_list("action", "actor_label")
    assert list(events) == [
        ("part.created", "ada"),
        ("revision.submitted", "ada"),
        ("revision.approved", "cleo"),
    ]


def act(client, revision, action, **data):
    url = reverse("review", args=["part", revision.pk])
    data = {"version": revision.version, "answer": action, **data}
    return client.post(url, data, follow=True)


def test_whole_path_through_the_pages(client, people, make_user):
    admin = make_user("admin", *ENGINEER, "category.manage", "kpn.manage", "import.run")
    client.force_login(admin)
    client.post(
        reverse("category_new"),
        {"code": "1201", "name": "Capacitors", "description": "", "active": "on"},
    )
    page = reverse("category_detail", args=["1201"])
    client.post(page, {"reserve": 1, "first": 1, "last": 100, "reason": "Old library"})
    assert "1201-101" in client.get(page).content.decode()

    data = {"kpn": "1201-007", "description": "100n", "notes": ""}
    new = reverse("part_new") + "?category=1201"
    assert client.post(new, data)["Location"] == "/parts/1201-007/"
    data = {"description": "1u", "notes": ""}
    assert (
        client.post(reverse("part_new") + "?category=1201", data)["Location"] == "/parts/1201-101/"
    )

    part = Part.objects.get(kpn="1201-101")
    act(client, latest(part), "send")
    client.force_login(people["cleo"])
    waiting = client.get(reverse("part_list"), {"status": "in_review"}).content.decode()
    assert "1201-101" in waiting and "1201-007" not in waiting
    act(client, latest(part), "approve", text="Fine")
    page = client.get("/parts/1201-101/").content.decode()
    assert "1, approved" in page and "Show review" in page and "<h2>Revisions" not in page
    history = client.get(reverse("part_history", args=["1201-101"])).content.decode()
    assert "<h2>Revisions</h2>" in history and "by" in history.split("<h2>Changes")[0]
    draft = client.get("/parts/1201-007/").content.decode().split("<main")[1]
    assert "100n" in draft and draft.count("Draft") == 1 and "Not approved" not in draft


def test_errors_are_shown_and_input_is_kept(client, people, part):
    client.force_login(people["ada"])
    url = reverse("part_edit", args=[part.kpn])
    source = str(latest(part).pk)
    page = client.post(
        url, {"source": source, "version": 99, "description": "my text", "notes": ""}
    )
    assert "Someone changed this" in page.content.decode()
    assert "my text" in page.content.decode()
    refused = act(client, latest(part), "approve")
    assert refused.status_code == 403


@pytest.mark.parametrize(
    ("name", "status"),
    [("part_list", 200), ("category_list", 200), ("part_new", 403), ("category_new", 403)],
)
def test_viewer_pages(client, make_user, name, status):
    client.force_login(make_user("viewer", "part.view"))
    assert client.get(reverse(name)).status_code == status


def test_parts_need_a_privilege(client, make_user, part):
    client.force_login(make_user("nobody"))
    for url in ("/parts/", f"/parts/{part.kpn}/", "/categories/", "/categories/1102/"):
        assert client.get(url).status_code == 403


def test_viewer_cannot_reserve_numbers(client, make_user, part):
    client.force_login(make_user("viewer", "part.view"))
    data = {"reserve": 1, "first": 5, "last": 9, "reason": "x"}
    assert client.post("/categories/1102/", data).status_code == 403


def test_search(client, people, part):
    client.force_login(people["ada"])
    for query, found in (("0603", True), ("1102-0", True), ("capacitor", False)):
        assert ("1102-001" in client.get("/parts/", {"q": query}).content.decode()) is found


def test_editing_an_approved_part(client, people, part):
    """Nothing is stored until the change is saved, and one page does everything."""
    approved(people, part)
    client.force_login(people["ada"])
    url = reverse("part_edit", args=[part.kpn])
    assert url in client.get(f"/parts/{part.kpn}/").content.decode()
    client.get(url)
    assert part.revisions.count() == 1

    first = latest(part)
    data = {"source": str(first.pk), "version": first.version, "notes": first.notes}
    same = data | {"description": first.description, "change_reason": "Why not"}
    assert "Nothing was changed" in client.post(url, same).content.decode()
    changed = data | {"description": "Better text"}
    assert "This field is required" in client.post(url, changed).content.decode()
    assert part.revisions.count() == 1

    changed["change_reason"] = "Clearer"
    assert client.post(url, changed).status_code == 302
    draft = latest(part)
    assert (draft.revision, draft.state, draft.change_reason) == (2, State.DRAFT, "Clearer")
    page = client.get(url).content.decode()
    assert 'value="Clearer"' in page and f"Approved: {first.description}" in page
    # The first page is still open somewhere.
    assert "Someone changed this" in client.post(url, changed).content.decode()

    data = {"source": str(draft.pk), "version": draft.version, "notes": "", "send": "1"}
    client.post(url, data | {"description": "Best text", "change_reason": "Clearer still"})
    sent = latest(part)
    assert (sent.revision, sent.state, sent.description) == (2, State.IN_REVIEW, "Best text")
    assert sent.change_reason == "Clearer still"
    assert client.get(url).status_code == 302  # not while it waits for approval
    assert url not in client.get(f"/parts/{part.kpn}/").content.decode()


def test_viewers_cannot_edit(client, make_user, part):
    client.force_login(make_user("viewer", "part.view"))
    url = reverse("part_edit", args=[part.kpn])
    assert client.get(url).status_code == 403
    assert url not in client.get(f"/parts/{part.kpn}/").content.decode()
