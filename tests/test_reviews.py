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
from sources.models import ApprovedSource, ManufacturerPart
from tests.helpers import ready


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
def item(ada):
    """An MPN that nobody approved yet."""
    return sources.create_mpn(ada, manufacturer="Vishay", mpn="CRCW0603", confirmed=True)


@pytest.fixture
def proposal(ada, draft, item):
    """The part has no approved revision, so the MPN goes along with its first one."""
    return sources.propose_source(ada, draft.part, ready(item))


@pytest.fixture
def part(ada, ben, draft):
    revision = parts.submit(ada, draft, draft.version)
    return parts.approve(ben, revision, revision.version).part


def said(subject):
    return [getattr(entry, "text", None) or entry.label for entry in services.conversation(subject)]


def test_who_can_be_asked(settings, make_user, ada, ben, eve, waiting):
    make_user("nobody")
    make_user("gone", "part.view", is_active=False)
    boss = make_user("boss", is_superuser=True)
    kind = services.KINDS["part"]
    assert services.candidates(kind, waiting) == ([ben, boss], [eve])  # not ada, who wrote it
    settings.ALLOW_SELF_APPROVAL = True
    assert ada in services.candidates(kind, waiting)[1]


def test_a_review_from_start_to_decision(ada, ben, eve, draft):
    revision = services.send(ada, draft, draft.version, to=eve, text="Is 1% enough?")
    assert services.waiting_for(eve) == [revision]
    assert services.waiting_for_others(ben) == [revision] and not services.waiting_for(ben)
    services.ask(ada, revision, ben)
    assert services.waiting_for(ben) == [revision] and not services.waiting_for_others(ben)

    services.comment(eve, revision, "Yes.")  # all that eve can do, so it is done
    assert not services.waiting_for(eve)
    services.comment(ben, revision, "I will look at it.")
    assert services.waiting_for(ben)  # still has to decide
    revision = services.send_back(ben, revision, revision.version, text="Add a note")
    assert services.returned(revision).reason == "Add a note"
    assert not services.waiting_for(ben)

    revision = services.send(ada, revision, revision.version)
    assert not services.returned(revision)
    assert services.waiting_for(eve) and services.waiting_for(ben)  # it is a new version
    revision = services.approve(ben, revision, revision.version, text="Good")
    assert not services.waiting_for(ben) and not services.waiting_for(eve)
    assert said(revision) == [
        "Sent for approval",
        "Asked to review",
        "Is 1% enough?",
        "Asked to review",
        "Yes.",
        "I will look at it.",
        "Returned for changes",
        "Sent for approval",
        "Revision approved",
    ]


def test_the_number_beside_reviews(make_user, ada, ben, eve, part, item):
    boss = make_user("boss", is_superuser=True)
    assert services.count_waiting_for(ben) == 0
    revision = parts.start_revision(ada, part, change_reason="x")
    services.send(ada, revision, 1)
    services.send(ada, item, item.version, to=boss)
    sources.propose_source(
        ada,
        parts.create_part(ada, part.category, description="Other"),
        ready(sources.create_mpn(ada, manufacturer="Vishay", mpn="B", confirmed=True)),
    )  # goes along with a draft, so it does not wait on its own
    for person, count in ((ben, 1), (boss, 2), (eve, 0), (ada, 0)):
        assert services.count_waiting_for(person) == count
        assert len(services.waiting_for(person)) == count
    assert services.waiting_for_others(ben) == [item]


def test_rules_for_asking(ada, ben, eve, waiting):
    with pytest.raises(PermissionDenied):
        services.ask(eve, waiting, ben)
    with pytest.raises(ValidationError, match="cannot review"):
        services.ask(ben, waiting, ada)
    reviewer = services.ask(ada, waiting, eve)
    with pytest.raises(ValidationError, match="already asked"):
        services.ask(ada, waiting, eve)
    with pytest.raises(PermissionDenied):
        services.unask(eve, reviewer)
    services.unask(ada, reviewer)
    assert not Reviewer.objects.exists()


def test_a_failed_request_sends_nothing(ada, draft):
    with pytest.raises(ValidationError, match="cannot review"):
        services.send(ada, draft, draft.version, to=ada)
    draft.refresh_from_db()
    assert draft.state == "draft"


def test_comments_are_permanent_and_end_with_the_decision(make_user, ada, ben, part, item):
    link = sources.propose_source(ada, part, ready(item))
    entry = services.comment(ben, link, " Which one? ")
    assert entry.text == "Which one?"
    with pytest.raises(ValidationError, match="Write a comment"):
        services.comment(ben, link, "  ")
    with pytest.raises(PermissionDenied):
        services.comment(make_user("nobody"), link, "Hello")
    for change in (
        lambda: Comment.objects.update(text="x"),
        lambda: Comment.objects.all().delete(),
    ):
        with pytest.raises(DatabaseError, match="cannot be changed"), transaction.atomic():
            change()
    services.approve(ben, link, 1)
    with pytest.raises(ValidationError, match="already decided"):
        services.comment(ada, link, "Too late")


def test_losing_access_empties_the_list(ada, eve, waiting):
    services.ask(ada, waiting, eve)
    eve.assignments.all().delete()
    assert not services.waiting_for(User.objects.get(pk=eve.pk))


# --- MPNs: approved on their own first, then for use in a part


def test_an_mpn_is_approved_before_parts_can_use_it(settings, ada, ben, part, item):
    with pytest.raises(ValidationError, match="not approved yet"):
        sources.propose_source(ada, part, item)
    item = services.send(ada, item, item.version)
    with pytest.raises(ValidationError, match="Take it back"):
        sources.update_mpn(
            ada, item, item.version, manufacturer="Vishay", mpn="X", description="",
            datasheet_url="", notes="", reason="x",
        )  # fmt: skip
    with pytest.raises(PermissionDenied):
        services.approve(ada, item, item.version)
    with pytest.raises(ValidationError, match="what needs to change"):
        services.send_back(ben, item, item.version, text=" ")
    item = services.send_back(ben, item, item.version, text="Datasheet?")
    item = services.send(ada, item, item.version)
    item = services.approve(ben, item, item.version)
    assert (item.state, item.decided_by) == (ManufacturerPart.State.APPROVED, ben)

    link = sources.propose_source(ada, part, item)
    assert services.waiting_for(ben) == [link]
    with pytest.raises(PermissionDenied):
        services.approve(ada, link, 1)
    assert services.approve(ben, link, 1).state == ApprovedSource.State.APPROVED


def test_who_changed_an_mpn_does_not_approve_it(make_user, ada, item):
    mia = make_user("mia", "part.view", "source.draft", "source.approve")
    item = sources.update_mpn(
        mia, item, item.version, manufacturer="Vishay", mpn="CRCW0603", description="Chip",
        datasheet_url="", notes="", reason="x",
    )  # fmt: skip
    item = services.send(ada, item, item.version)
    with pytest.raises(PermissionDenied):
        services.approve(mia, item, item.version)
    assert services.count_waiting_for(mia) == 0


def test_a_part_is_approved_together_with_its_new_mpns(ada, ben, draft, proposal):
    with pytest.raises(ValidationError, match="together with 1102-001 revision 1"):
        sources.approve_source(ben, proposal)
    revision = services.send(ada, draft, draft.version)
    assert services.waiting_for(ben) == [revision]  # one item, not two
    services.approve(ben, revision, revision.version)
    proposal.refresh_from_db()
    assert (proposal.state, proposal.decided_by) == (ApprovedSource.State.APPROVED, ben)
    revision.refresh_from_db()
    assert sources.mpns_of(revision) == [proposal]


def test_approving_a_part_needs_the_right_for_its_mpns(make_user, ada, draft, proposal):
    pat = make_user("pat", "part.view", "part.approve")
    revision = services.send(ada, draft, draft.version)
    assert "new MPNs" in services.why_not(pat, revision)
    with pytest.raises(PermissionDenied):
        services.approve(pat, revision, revision.version)
    assert services.count_waiting_for(pat) == 0
    services.send_back(pat, revision, revision.version, text="Another MPN please")

    mia = make_user("mia", "part.view", "part.approve", "source.draft", "source.approve")
    other = sources.create_mpn(ada, manufacturer="Yageo", mpn="RC0603", confirmed=True)
    sources.propose_source(mia, draft.part, ready(other))
    revision.refresh_from_db()
    revision = services.send(ada, revision, revision.version)
    assert "You proposed one" in services.why_not(mia, revision)


def test_a_new_mpn_during_the_review_needs_another_look(ada, ben, draft, item):
    revision = services.send(ada, draft, draft.version)
    link = sources.propose_source(ada, draft.part, ready(item))
    with pytest.raises(Outdated):
        services.approve(ben, revision, revision.version)
    revision.refresh_from_db()
    seen = revision.version
    sources.withdraw_source(ada, link)
    with pytest.raises(Outdated):
        services.approve(ben, revision, seen)


def test_giving_up_a_new_part_gives_up_its_mpns(ada, draft, proposal):
    parts.withdraw(ada, draft, draft.version, note="Not needed")
    proposal.refresh_from_db()
    assert proposal.state == ApprovedSource.State.REMOVED


def test_taking_back_allows_changes_again(ada, eve, waiting):
    with pytest.raises(PermissionDenied):
        parts.take_back(eve, waiting, waiting.version)
    revision = parts.take_back(ada, waiting, waiting.version)
    assert parts.edit_draft(ada, revision, revision.version, description="New", notes="")


# --- Pages


def test_pages(client, ada, ben, eve, draft):
    page = reverse("review", args=["part", draft.pk])
    client.force_login(ada)
    home = client.get("/parts/1102-001/").content.decode()
    assert page in home and "Review and send" in home
    shown = client.get(page).content.decode()
    assert "Everyone who can approve" in shown and "Send for approval" in shown
    data = {"version": 1, "answer": "send", "to": eve.pk, "text": "Please"}
    assert client.post(page, {**data, "to": "x"}).status_code == 404
    assert client.post(page, data)["Location"] == page
    assert "Your own work" in client.get(reverse("review_list")).content.decode()
    ask = reverse("review_ask", args=["part", draft.pk])
    assert "Choose a person" in client.post(ask, {"to": ""}, follow=True).content.decode()
    client.post(ask, {"to": ben.pk})

    client.force_login(eve)
    listed = client.get(reverse("review_list")).content.decode()
    assert "1102-001 revision 1" in listed and "1 waiting for you" in listed
    shown = client.get(page).content.decode()
    assert 'value="approve"' not in shown and 'value="return"' not in shown
    assert client.post(page, {"version": 2, "answer": "approve"}).status_code == 403
    client.post(page, {"version": 2, "answer": "comment", "text": "<b>ok</b>"})
    assert "&lt;b&gt;ok" in client.get(page).content.decode()
    assert "Nothing is waiting for you" in client.get(reverse("review_list")).content.decode()

    client.force_login(ben)
    kept = client.post(page, {"version": 1, "answer": "return", "text": "Keep my text"})
    assert "Keep my text" in kept.content.decode() and kept.status_code == 200  # outdated
    assert client.post(page, {"version": 2, "answer": "odd"}).status_code == 404
    client.post(page, {"version": 2, "answer": "approve", "text": "Fine"})
    shown = client.get(page).content.decode()
    assert "Fine" in shown and "<textarea" not in shown
    assert client.get(reverse("review", args=["pcb", draft.pk])).status_code == 403


def test_sending_from_the_edit_pages(client, ada, ben, part):
    client.force_login(ada)
    url = reverse("mpn_new")
    data = {"manufacturer": "Vishay", "mpn": "A1", "rohs": "unknown", "send": "1", "to": ben.pk}
    assert "new manufacturer" in client.post(url, data).content.decode()
    client.post(url, {**data, "confirm": "on"})
    item = ManufacturerPart.objects.get()
    assert item.state == "waiting" and services.waiting_for(ben) == [item]
    edit = reverse("mpn_edit", args=[item.pk])
    assert client.get(edit).status_code == 302
    client.post(reverse("review_take_back", args=["mpn", item.pk]), {"version": item.version})
    assert "Send for approval" in client.get(edit).content.decode()

    url = reverse("part_edit", args=[part.kpn])
    data = {"source": part.current_id, "version": part.current.version, "notes": "n", "send": "1"}
    data |= {"description": "Better", "change_reason": "Clearer", "to": ben.pk}
    client.post(url, data)
    revision = part.revisions.first()
    assert revision.state == "in_review" and revision in services.waiting_for(ben)


def test_an_mpn_of_a_new_part_leads_to_the_part(client, ada, ben, draft, proposal):
    client.force_login(ben)
    page = reverse("review", args=["part", draft.pk])
    assert client.get(reverse("review", args=["use", proposal.pk]))["Location"] == page
    assert "CRCW0603" in client.get(page).content.decode()
    client.force_login(ada)
    remove = reverse("source_remove", args=[proposal.pk])
    assert client.post(remove, {"back": "part"})["Location"] == "/parts/1102-001/"
    client.get("/parts/1102-001/")  # shows the message once
    assert "CRCW0603" not in client.get(page).content.decode()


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
    page = client.get(reverse("review", args=["part", second.pk])).content.decode()
    assert "Compared with revision 1." in page and "1 unchanged" in page
    assert "<ins>&lt;i&gt;70 °C</ins>" in page
    # Afterwards the review page still shows what this revision changed.
    second = parts.submit(ada, second, second.version)
    second = parts.approve(ben, second, second.version)
    kept = client.get(reverse("review", args=["part", second.pk])).content.decode()
    assert "Compared with revision 1." in kept
    old = client.get(reverse("review", args=["part", first.pk])).content.decode()
    assert "Compared with" not in old and "Content" in old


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
    products.release(make_user("joe", "product.release"), first, first.version)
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
    shown = client.get(reverse("review", args=["pcb", second.pk])).content.decode()
    assert "Compared with revision A." in shown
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


def test_mpn_comparison(client, ada, ben, part, item):
    other = sources.create_mpn(ada, manufacturer="Yageo", mpn="RC0603", confirmed=True)
    sources.approve_source(ben, sources.propose_source(ada, part, ready(other)))
    link = sources.propose_source(ada, part, ready(item))
    client.force_login(ben)
    shown = client.get(reverse("review", args=["use", link.pk])).content.decode()
    table = shown.split("<table")[1]
    assert table.index("CRCW0603") < table.index(">RC0603<") < table.index("Already in use")


def test_pcb_from_draft_to_release(client, make_user, settings, tmp_path):
    settings.STORAGES = {
        **settings.STORAGES,
        "blobs": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": tmp_path},
        },
    }
    ann = make_user("ann", "product.view", "product.edit")
    joe = make_user("joe", "product.view", "product.release")
    revision = products.start_pcb_revision(ann, products.create_pcb(ann, name="Control"), name="A")
    with pytest.raises(ValidationError, match="BOM first"):
        services.send(ann, revision, revision.version, to=joe)
    bom = SimpleUploadedFile("bom.csv", b"KPN,Qty,Reference\n1-1,1,R1\n")
    revision = products.upload_bom(ann, revision, bom)
    revision = services.send(ann, revision, revision.version, to=joe)
    assert services.waiting_for(joe) == [revision]
    change = {"name": "A", "notes": "New", "repository_ref": ""}
    with pytest.raises(ValidationError, match="waiting for approval"):
        products.update_pcb_revision(ann, revision, revision.version, **change)
    revision = services.send_back(joe, revision, revision.version, text="Notes are missing")
    revision = products.update_pcb_revision(ann, revision, revision.version, **change)
    revision = services.send(ann, revision, revision.version)
    client.force_login(joe)
    assert "Waiting for" in client.get(reverse("pcb_revision", args=[revision.pk])).content.decode()
    page = reverse("review", args=["pcb", revision.pk])
    shown = client.get(page).content.decode()
    assert "Unknown number: 1 BOM line<" in shown and "?problem=Unknown+number#bom" in shown
    assert ">Release</button>" in shown and "Notes are missing" in shown
    client.post(page, {"version": revision.version, "answer": "approve"})
    revision.refresh_from_db()
    assert revision.is_released and not services.waiting_for(joe)
    assert "Unknown number" not in client.get(page).content.decode()


def test_own_pcb_work_waits_for_someone_else(client, make_user, settings, tmp_path):
    location = {"location": tmp_path}
    backend = {"BACKEND": "django.core.files.storage.FileSystemStorage", "OPTIONS": location}
    settings.STORAGES = {**settings.STORAGES, "blobs": backend}
    ann = make_user("ann", "product.view", "product.edit", "product.release")
    joe = make_user("joe", "product.view", "product.release")
    revision = products.start_pcb_revision(ann, products.create_pcb(ann, name="Control"), name="A")
    assert services.own_work(ann) == [revision]
    bom = SimpleUploadedFile("bom.csv", b"KPN,Qty,Reference\n1-1,1,R1\n")
    revision = products.upload_bom(ann, revision, bom)
    revision = services.send(ann, revision, revision.version)
    assert not services.waiting_for(ann) and services.waiting_for(joe) == [revision]
    assert services.candidates(services.KINDS["pcb"], revision) == ([joe], [])
    client.force_login(ann)
    page = reverse("review", args=["pcb", revision.pk])
    shown = client.get(page).content.decode()
    assert "someone else must release it" in shown and ">Release</button>" not in shown
    sent = client.post(page, {"version": revision.version, "answer": "approve"})
    assert sent.status_code == 403


def test_a_changed_part_shows_the_mpns_it_keeps(client, ada, ben, part, item):
    sources.approve_source(ben, sources.propose_source(ada, part, ready(item)))
    client.force_login(ben)

    def shown(**changes):
        revision = parts.start_revision(ada, part, change_reason="New voltage")
        revision = parts.edit_draft(
            ada,
            revision,
            revision.version,
            **{"description": revision.description, "notes": revision.notes, **changes},
        )
        revision = parts.submit(ada, revision, revision.version)
        page = client.get(reverse("review", args=["part", revision.pk])).content.decode()
        parts.withdraw(ada, revision, revision.version, note="Test")
        return page

    page = shown(notes="Now 100 V")
    assert "CRCW0603" in page and "Already in use" in page
    assert "The MPN already in use stays approved. Check that it still fits" in page
    page = shown()
    assert "Already in use" in page and "Check that" not in page  # nothing has changed
