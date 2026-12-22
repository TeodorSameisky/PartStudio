import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.urls import reverse

from accounts.models import User
from parts import services as parts
from parts.models import Category
from parts.services import Outdated
from products import services as products
from reviews import services
from reviews.compare import compare_part, compare_pcb
from reviews.models import Comment, Reviewer
from sources import services as sources


@pytest.fixture
def ada(make_user):
    return make_user(
        "ada", "part.view", "part.draft", "part.submit", "source.draft", "product.edit"
    )


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "part.approve", "source.approve")


@pytest.fixture
def eve(make_user):
    return make_user("eve", "part.view")


@pytest.fixture
def draft(ada):
    category = Category.objects.create(code="1102", name="Resistors")
    return parts.create_part(ada, category, description="Resistor").revisions.get()


@pytest.fixture
def waiting(ada, draft):
    return parts.submit(ada, draft, draft.version)


@pytest.fixture
def proposal(ada, draft):
    item = sources.create_mpn(ada, manufacturer="Vishay", mpn="CRCW0603", confirmed=True)
    return sources.propose_source(ada, draft.part, item)


def test_who_can_be_asked(settings, make_user, ada, ben, eve, waiting):
    make_user("nobody")
    make_user("gone", "part.view", is_active=False)
    boss = make_user("boss", is_superuser=True)
    assert services.candidates(waiting) == ([ben, boss], [eve])  # not ada, who wrote it
    settings.ALLOW_SELF_APPROVAL = True
    assert ada in services.candidates(waiting)[1]


def test_a_review_from_start_to_decision(ada, ben, eve, draft):
    services.assign(ada, draft, eve)
    services.assign(ada, draft, ben)
    assert not services.assigned_to(eve)  # a draft is not ready for review
    revision = parts.submit(ada, draft, draft.version)
    assert services.assigned_to(eve).count() == 1

    services.comment(ada, revision, "Is 1% enough?")
    services.finish(eve, revision, revision.version, text="Yes.")
    assert not services.assigned_to(eve) and services.assigned_to(ben)
    revision = parts.return_for_changes(ben, revision, revision.version, note="Add a note")
    revision = parts.submit(ada, revision, revision.version)
    assert services.assigned_to(eve)  # it is a new version, so the review is due again

    services.finish(eve, revision, revision.version)
    revision = parts.approve(ben, revision, revision.version)
    assert not services.assigned_to(ben)
    panel = services.panel(ada, revision)
    assert [r.done for r in panel["reviewers"]] == [True, False] and not panel["open"]
    said = [getattr(entry, "text", None) or entry.label for entry in panel["talk"]]
    assert said == [
        "Asked to review",
        "Asked to review",
        "Sent for approval",
        "Is 1% enough?",
        "Yes.",
        "Reviewed",
        "Returned for changes",
        "Sent for approval",
        "Reviewed",
        "Revision approved",
    ]


def test_rules_for_asking(ada, ben, eve, waiting):
    with pytest.raises(PermissionDenied):
        services.assign(eve, waiting, ben)
    with pytest.raises(ValidationError, match="cannot review"):
        services.assign(ben, waiting, ada)
    reviewer = services.assign(ada, waiting, eve)
    with pytest.raises(ValidationError, match="already asked"):
        services.assign(ada, waiting, eve)
    with pytest.raises(PermissionDenied):
        services.unassign(eve, reviewer)
    with pytest.raises(PermissionDenied):
        services.finish(ben, waiting, waiting.version)
    with pytest.raises(Outdated):
        services.finish(eve, waiting, waiting.version - 1)
    services.unassign(ada, reviewer)
    assert not Reviewer.objects.exists()


def test_comments_are_permanent_and_end_with_the_decision(make_user, ada, ben, proposal):
    entry = services.comment(ben, proposal, " Which one? ")
    assert entry.text == "Which one?"
    with pytest.raises(ValidationError, match="Write a comment"):
        services.comment(ben, proposal, "  ")
    with pytest.raises(PermissionDenied):
        services.comment(make_user("nobody"), proposal, "Hello")
    for change in (
        lambda: Comment.objects.update(text="x"),
        lambda: Comment.objects.all().delete(),
    ):
        with pytest.raises(DatabaseError, match="cannot be changed"), transaction.atomic():
            change()
    sources.approve_source(ben, proposal)
    with pytest.raises(ValidationError, match="already decided"):
        services.comment(ada, proposal, "Too late")


def test_losing_access_empties_the_list(ada, eve, waiting):
    services.assign(ada, waiting, eve)
    eve.assignments.all().delete()
    assert not services.assigned_to(User.objects.get(pk=eve.pk))


def test_pages(client, ada, ben, eve, waiting, proposal):
    client.force_login(ada)
    page = "/parts/1102-001/"
    assert "Nobody has been asked" in client.get(page).content.decode()
    url = reverse("review_assign", args=["part", waiting.pk])
    assert client.post(url, {"user": eve.pk})["Location"] == page + "#review"
    assert "Choose a person" in client.post(url, {"user": ""}, follow=True).content.decode()
    assert client.post(url, {"user": "x"}).status_code == 404
    client.post(reverse("review_assign", args=["mpn", proposal.pk]), {"user": ben.pk})
    assert "Your own work" in client.get(reverse("review_list")).content.decode()

    client.force_login(eve)
    listed = client.get(reverse("review_list")).content.decode()
    assert "1102-001 revision 1" in listed and "1 waiting for you" in listed
    assert "Choose a person" not in client.get(page).content.decode()
    data = {"text": "<b>ok</b>", "done": "1", "version": waiting.version}
    client.post(reverse("review_comment", args=["part", waiting.pk]), data)
    shown = client.get(page).content.decode()
    assert "&lt;b&gt;ok" in shown and "Mark as reviewed" not in shown
    assert "Nothing is waiting for you" in client.get(reverse("review_list")).content.decode()

    client.force_login(ben)
    talk = reverse("review", args=["mpn", proposal.pk])
    assert "Approve" in client.get(talk).content.decode()
    decide = reverse("source_action", args=[proposal.pk, "approve"])
    assert client.post(decide, {"back": "review"})["Location"] == talk
    assert "Add comment" not in client.get(talk).content.decode()
    assert client.get(reverse("review", args=["pcb", proposal.pk])).status_code == 403
    assert client.get(reverse("review", args=["part", waiting.pk]))["Location"].startswith(page)


def test_part_comparison(client, ada, ben, draft, waiting):
    assert compare_part(waiting) is None
    first = parts.approve(ben, waiting, waiting.version)
    second = parts.start_revision(ada, first.part, change_reason="Better text")
    assert compare_part(second).changes == 0
    second = parts.edit_draft(ada, second, second.version, description="Resistor", notes="<i>70 °C")
    found = compare_part(second)
    assert [(r.name, r.before, r.after) for r in found.groups[0].rows if r.changed] == [
        ("Notes", "", "<i>70 °C")
    ]
    client.force_login(ben)
    page = client.get("/parts/1102-001/").content.decode()
    assert "1 change since the last approved revision, 1" in page
    assert "<ins>&lt;i&gt;70 °C</ins>" in page
    # Afterwards the review page still shows what this revision changed.
    second = parts.submit(ada, second, second.version)
    second = parts.approve(ben, second, second.version)
    kept = client.get(reverse("review", args=["part", second.pk])).content.decode()
    assert "1 change since" in kept
    old = client.get(reverse("review", args=["part", first.pk])).content.decode()
    assert "What changed" not in old and "Content" in old


def test_pcb_comparison(client, make_user, settings, tmp_path):
    settings.STORAGES = {
        **settings.STORAGES,
        "blobs": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": tmp_path, "allow_overwrite": True},
        },
    }
    ann = make_user("ann", "product.view", "product.edit", "product.release")
    pcb = products.create_pcb(ann, name="Control")

    def build(name, bom, files):
        revision = products.start_pcb_revision(ann, pcb, name=name, repository_ref=f"v{name}")
        text = "KPN,Qty,Reference,Value\n" + bom
        revision = products.upload_bom(ann, revision, SimpleUploadedFile("bom.csv", text.encode()))
        for file_name, content in files.items():
            products.add_file(
                ann,
                revision,
                kind="fabrication" if "gerber" in file_name else "test",
                upload=SimpleUploadedFile(file_name, content),
            )
        revision.refresh_from_db()
        return revision

    first = build(
        "A",
        "1-1,2,R1 R2,\n1-2,1,C1,\n1-3,2,L10 L2,\n1-5,2,D1 D2,\n,1,X1,Screw\n",
        {"gerber.zip": b"one", "plan.txt": b"same", "old.txt": b"old"},
    )
    assert compare_pcb(first) is None
    products.release(ann, first, first.version)
    second = build(
        "B",
        "1-1,2,R2 R1,\n1-2,3,C1 C2 C3,\n1-4,1,L1,\n1-5,2,D2 D3,\n,1,X1,Screw\n",
        {"gerber.zip": b"two", "plan.txt": b"same"},
    )
    found = compare_pcb(second)
    details, files = found.groups
    bom = found.bom
    assert [(r.before, r.after) for r in details.rows] == [("vA", "vB")]
    assert [(r.kpn, r.after, r.references) for r in bom.added] == [("1-4", "1", ["L1"])]
    assert [
        (r.kpn, r.before, r.after, r.new_references, r.old_references) for r in bom.changed
    ] == [
        ("1-2", "1", "3", ["C2", "C3"], []),
        ("1-5", "2", "2", ["D3"], ["D1"]),
    ]
    assert [(r.kpn, r.before, r.references) for r in bom.deleted] == [("1-3", "2", ["L2", "L10"])]
    assert bom.unchanged == 2  # another order of the references is no change
    assert [(r.before, r.after, r.note) for r in files.rows] == [
        ("gerber.zip", "gerber.zip", "Same name, new content"),
        ("old.txt", None, ""),
    ]
    assert files.unchanged == 1
    client.force_login(ann)
    shown = client.get(reverse("pcb_revision", args=[second.pk])).content.decode()
    assert "7 changes since the last released revision, A" in shown
    assert "BOM: 1 added, 2 changed, 1 deleted, 2 unchanged." in shown
    assert (
        shown.index(">Added</span>")
        < shown.index(">Changed</span>")
        < shown.index(">Deleted</span>")
    )


def test_counting_comments_keeps_the_order(ada, ben, waiting):
    part = parts.approve(ben, waiting, waiting.version).part
    for _ in range(3):
        revision = parts.start_revision(ada, part, change_reason="Next")
        parts.withdraw(ada, revision, revision.version, note="Not needed")
    found = services.with_comments(part.revisions.all())
    assert found.ordered and [item.revision for item in found] == [4, 3, 2, 1]


def test_mpn_comparison(client, ada, ben, draft, proposal):
    client.force_login(ben)
    page = reverse("review", args=["mpn", proposal.pk])
    assert "this would be the first" in client.get(page).content.decode()
    other = sources.create_mpn(ada, manufacturer="Yageo", mpn="RC0603", confirmed=True)
    sources.approve_source(ben, sources.propose_source(ada, draft.part, other))
    shown = client.get(page).content.decode().split("Compared with")[1]
    assert shown.index("CRCW0603") < shown.index(">RC0603<")


def test_pcb_drafts(client, make_user, ada):
    ann = make_user("ann", "product.view", "product.edit")
    joe = make_user("joe", "product.view", "product.release")
    revision = products.start_pcb_revision(ann, products.create_pcb(ann, name="Control"), name="A")
    services.assign(ann, revision, joe)
    services.finish(joe, revision, revision.version)
    assert not services.assigned_to(joe)
    revision = products.update_pcb_revision(
        ann, revision, revision.version, name="A", notes="New", repository_ref=""
    )
    assert services.assigned_to(joe)
    client.force_login(joe)
    shown = client.get(reverse("pcb_revision", args=[revision.pk])).content.decode()
    assert "Changed since the review" in shown and "Mark as reviewed" in shown
