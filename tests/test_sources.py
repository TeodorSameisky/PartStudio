from datetime import date, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditEvent
from parts.models import Category
from parts.services import Outdated, approve, create_part, submit
from sources import services
from sources.models import ApprovedSource, Manufacturer, ManufacturerPart, Status
from tests.helpers import ready

State = ApprovedSource.State


@pytest.fixture
def ada(make_user):
    return make_user("ada", "part.view", "part.draft", "part.submit", "source.draft")


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "source.draft", "source.approve")


@pytest.fixture
def parts(ada, make_user):
    """Approved parts, so an MPN for them is decided on its own."""
    category = Category.objects.create(code="1102", name="Resistors")
    cleo = make_user("cleo", "part.approve")
    found = [create_part(ada, category, description=f"Resistor {n}") for n in range(3)]
    for part in found:
        approve(cleo, submit(ada, part.revisions.get(), 1), 2)
        part.refresh_from_db()
    return found


def mpn(actor, number="CRCW0603", manufacturer="Vishay", **fields):
    item = services.create_mpn(
        actor, manufacturer=manufacturer, mpn=number, confirmed=True, **fields
    )
    return ready(item)


def approved(ada, ben, part, item):
    return services.approve_source(ben, services.propose_source(ada, part, item))


def status(actor, item, value, **fields):
    return services.set_status(actor, item, status=value, source="Website", **fields)


# --- Manufacturers and MPNs


def test_new_manufacturer_needs_confirmation(ada):
    with pytest.raises(services.NeedsConfirmation, match="new manufacturer"):
        services.create_mpn(ada, manufacturer="Vishay", mpn="CRCW0603")
    assert not Manufacturer.objects.exists()
    mpn(ada)
    services.create_mpn(ada, manufacturer=" VISHAY ", mpn="OTHER-1")
    assert Manufacturer.objects.count() == 1


def test_similar_mpn_needs_confirmation_and_same_is_refused(ada):
    mpn(ada, "LM358-N")
    with pytest.raises(services.NeedsConfirmation, match="looks similar"):
        services.create_mpn(ada, manufacturer="Vishay", mpn="lm358n")
    with pytest.raises(ValidationError, match="already exists"):
        mpn(ada, "LM358-N")
    mpn(ada, "LM358-N", "Texas Instruments")
    assert ManufacturerPart.objects.count() == 2


@pytest.mark.parametrize("fields", [{"number": "--"}, {"number": " "}, {"manufacturer": "?"}])
def test_empty_names_are_refused(ada, fields):
    with pytest.raises(ValidationError):
        mpn(ada, **fields)
    assert not ManufacturerPart.objects.exists()


def test_other_spellings_find_the_manufacturer(ada):
    item = mpn(ada, manufacturer="Texas Instruments")
    maker = services.update_manufacturer(
        ada, item.manufacturer, name="TI", other_name="National", reason="New name"
    )
    for name in ("Texas-Instruments", "ti", "NATIONAL"):
        assert services.find_manufacturer(name) == maker
    other = mpn(ada, manufacturer="Onsemi").manufacturer
    with pytest.raises(ValidationError, match="already means TI"):
        services.update_manufacturer(ada, other, name="Onsemi", other_name="National", reason="x")


def test_approved_mpn_keeps_its_identity(ada):
    item = services.create_mpn(ada, manufacturer="Vishay", mpn="CRCW0603", confirmed=True)
    fields = {"manufacturer": "Vishay", "datasheet_url": "", "notes": "", "reason": "Typo"}
    item = services.update_mpn(ada, item, 1, mpn="CRCW0402", description="a", **fields)
    ready(item)
    with pytest.raises(ValidationError, match="fixed"):
        services.update_mpn(ada, item, 2, mpn="CRCW0805", description="a", **fields)
    services.update_mpn(ada, item, 2, mpn="CRCW0402", description="b", **fields)
    with pytest.raises(Outdated):
        services.update_mpn(ada, item, 2, mpn="CRCW0402", description="c", **fields)


# --- Status


def test_status_is_recorded_with_history(ada):
    item = status(ada, mpn(ada), Status.ACTIVE)
    item = status(ada, item, Status.LAST_BUY, last_buy_date=date(2027, 6, 1))
    assert (item.status, item.last_buy_date) == ("last_buy", date(2027, 6, 1))
    assert [entry.status for entry in item.status_history.all()] == ["last_buy", "active"]
    assert status(ada, item, Status.OBSOLETE).last_buy_date is None
    assert AuditEvent.objects.filter(action="mpn.status").count() == 3


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "last_buy", "source": "x"},
        {"status": "active", "source": " "},
        {"status": "odd", "source": "x"},
    ],
)
def test_incomplete_status_is_refused(ada, fields):
    item = mpn(ada)
    with pytest.raises(ValidationError):
        services.set_status(ada, item, **fields)


def test_status_check_becomes_due(ada):
    never, fresh, old, gone = (mpn(ada, f"A{n}") for n in range(4))
    for item in (fresh, old):
        status(ada, item, Status.ACTIVE)
    status(ada, gone, Status.OBSOLETE)
    long_ago = timezone.now() - timedelta(days=400)
    ManufacturerPart.objects.filter(pk__in=[old.pk, gone.pk]).update(checked_at=long_ago)
    assert set(services.check_due(ManufacturerPart.objects.all())) == {never, old}


# --- Approval for a KPN


def test_status_change_reaches_every_part_without_a_revision(client, ada, ben, parts):
    item = mpn(ada)
    for part in parts[:2]:
        approved(ada, ben, part, item)
    status(ada, item, Status.OBSOLETE)
    client.force_login(ada)
    for part in parts[:2]:
        assert "Obsolete" in client.get(f"/parts/{part.kpn}/").content.decode()
        assert part.revisions.count() == 1


def test_nobody_approves_their_own_proposal(ada, ben, parts, settings):
    link = services.propose_source(ben, parts[0], mpn(ada))
    with pytest.raises(PermissionDenied):
        services.approve_source(ben, link)
    with pytest.raises(PermissionDenied):
        services.approve_source(ada, link)
    settings.ALLOW_SELF_APPROVAL = True
    assert services.approve_source(ben, link).state == State.APPROVED


def test_link_can_be_removed_and_proposed_again(ada, ben, parts):
    item = mpn(ada)
    link = approved(ada, ben, parts[0], item)
    with pytest.raises(ValidationError, match="already listed"):
        services.propose_source(ada, parts[0], item)
    with pytest.raises(ValidationError, match="why"):
        services.remove_source(ben, link, note=" ")
    services.remove_source(ben, link, note="Solder problems")
    with pytest.raises(Outdated):
        services.remove_source(ben, link, note="Again")
    again = services.propose_source(ada, parts[0], item)
    services.reject_source(ben, again, note="No")
    assert parts[0].sources.count() == 2


def test_parts_without_an_active_mpn_come_first(ada, ben, parts):
    good, ending, waiting = mpn(ada, "GOOD"), mpn(ada, "ENDING"), mpn(ada, "WAITING")
    status(ada, good, Status.ACTIVE)
    status(ada, waiting, Status.ACTIVE)
    status(ada, ending, Status.NRND)
    approved(ada, ben, parts[0], good)
    approved(ada, ben, parts[0], ending)
    approved(ada, ben, parts[1], ending)
    services.propose_source(ada, parts[1], waiting)  # not approved, so it does not help yet
    approved(ada, ben, parts[2], good)
    result = [(part.kpn, part.active, part.ending) for part in services.parts_at_risk()]
    assert result == [("1102-002", 0, 1), ("1102-001", 1, 1)]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE sources_statusrecord SET source = 'x'",
        "DELETE FROM sources_statusrecord",
        "DELETE FROM sources_approvedsource",
        "UPDATE sources_approvedsource SET state = 'approved'",
    ],
)
def test_database_keeps_history(ada, ben, parts, sql):
    item = status(ada, mpn(ada), Status.ACTIVE)
    services.reject_source(ben, services.propose_source(ada, parts[0], item), note="No")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


# --- Pages


def test_whole_path_through_the_pages(client, ada, ben, parts):
    client.force_login(ada)
    data = {"manufacturer": "Vishay", "mpn": "CRCW0603", "rohs": "compliant"}
    data |= {"status": "active", "source": "https://example.com/x"}
    doubtful = client.post(reverse("mpn_new"), data)
    assert "new manufacturer" in doubtful.content.decode()
    client.post(reverse("mpn_new"), {**data, "confirm": "on"})
    client.post("/parts/1102-001/mpns/", {"mpn": "CRCW0603"})
    assert not ApprovedSource.objects.exists()  # the MPN itself comes first
    item = ManufacturerPart.objects.get()
    assert item.status == Status.ACTIVE and item.checked_at
    review = reverse("review", args=["mpn", item.pk])
    client.post(review, {"version": item.version, "answer": "send", "text": "Please check"})
    client.force_login(ben)
    assert "Please check" in client.get(review).content.decode()
    client.post(review, {"version": item.version + 1, "answer": "approve"})
    client.force_login(ada)
    for kpn in ("1102-001", "1102-002"):
        client.post(f"/parts/{kpn}/mpns/", {"mpn": "CRCW0603"})
    added = client.post("/parts/1102-003/mpns/", {"mpn": "crcw-0603"}, follow=True)
    assert "was added and waits for approval" in added.content.decode()

    client.force_login(ben)
    assert "1102-003" in client.get(reverse("review_list")).content.decode()
    for link in ApprovedSource.objects.all():
        client.post(reverse("review", args=["use", link.pk]), {"version": 1, "answer": "approve"})
    assert "3 parts" in client.get(reverse("mpn_list"), {"q": "vishay"}).content.decode()


def test_bad_input_on_the_mpn_page(client, ada, parts):
    client.force_login(ada)
    evil = client.post(
        reverse("mpn_new"),
        {"manufacturer": "Vishay", "mpn": "X1", "datasheet_url": "javascript:alert(1)"},
    )
    assert "Enter a valid URL" in evil.content.decode()


def test_datasheet_icon_on_the_part_page(client, ada, parts):
    link = "https://example.com/ds.pdf"
    services.propose_source(ada, parts[0], mpn(ada, datasheet_url=link))
    services.propose_source(ada, parts[1], mpn(ada, "NO-DATASHEET"))
    client.force_login(ada)
    page = client.get("/parts/1102-001/").content.decode()
    assert f'href="{link}"' in page and 'aria-label="Datasheet of CRCW0603' in page
    assert "Datasheet of" not in client.get("/parts/1102-002/").content.decode()


def test_remove_icon_has_a_name(client, ada, ben, parts):
    approved(ada, ben, parts[0], mpn(ada))
    client.force_login(ben)
    page = client.get("/parts/1102-001/").content.decode()
    assert page.count('aria-label="Remove Vishay CRCW0603 for 1102-001"') == 2


def test_rohs(client, ada, ben, parts):
    item = mpn(ada, rohs="compliant")
    assert mpn(ada, "OTHER").rohs == "unknown"
    approved(ada, ben, parts[0], item)
    client.force_login(ada)
    url = reverse("mpn_edit", args=[item.pk])
    data = {"manufacturer": "Vishay", "mpn": "CRCW0603", "version": item.version, "reason": "Lead"}
    assert client.post(url, {**data, "rohs": "maybe"}).status_code == 200
    assert client.post(url, {**data, "rohs": "exemption"}).status_code == 302
    event = AuditEvent.objects.latest("at")
    assert event.changes == [("rohs", "Compliant", "Compliant with exemption")]
    assert "Compliant with exemption" in client.get("/parts/1102-001/").content.decode()
    listed = client.get(reverse("mpn_list"), {"rohs": "exemption"}).content.decode()
    assert "CRCW0603" in listed and "OTHER" not in listed


def test_mpn_suggestions(client, make_user, ada, parts):
    for number, maker in (("CRCW0603-10K", "Vishay"), ("RC0603", "Yageo"), ("X-RC0603", "Yageo")):
        mpn(ada, number, maker, description="Chip resistor")
    services.propose_source(ada, parts[0], mpn(ada, "RC0603-USED", "Yageo"))
    mpn(ada, "<b>RC0603", "Evil & Co")

    def suggested(text):
        return [item.mpn for item in services.suggest_mpns(parts[0], text)]

    assert suggested("crcw 0603 10k") == ["CRCW0603-10K"]
    assert suggested("yageo") == ["RC0603", "X-RC0603"]
    assert suggested("chip vishay") == ["CRCW0603-10K"]
    assert suggested("rc0603")[-1] == "X-RC0603"  # those that start with the text come first
    assert suggested(" ") == suggested("--") == suggested("nothing") == []
    assert "RC0603-USED" in [item.mpn for item in services.suggest_mpns(parts[1], "yageo")]

    client.force_login(ada)
    url = reverse("mpn_suggestions", args=["1102-001"])
    page = client.get(url, {"q": "rc0603"}).content.decode()
    assert "&lt;b&gt;RC0603" in page and "<b><b>" not in page
    unknown = client.get(url, {"q": "ZZ 1&2"}).content.decode()
    assert "No other approved MPN matches" in unknown and "/mpns/new/?mpn=ZZ%201%262" in unknown
    assert "is already listed" in client.get(url, {"q": "rc0603-used"}).content.decode()
    draft = services.create_mpn(ada, manufacturer="Vishay", mpn="DRAFT-1", confirmed=True)
    page = client.get(url, {"q": "draft1"}).content.decode()
    assert "not approved yet" in page and reverse("mpn_detail", args=[draft.pk]) in page
    assert "Create MPN" not in page
    sent = client.post("/parts/1102-001/mpns/", {"mpn": "ZZ-9"}, follow=True).content.decode()
    assert "ZZ-9 does not exist yet" in sent and 'value="ZZ-9"' in sent
    client.force_login(make_user("viewer", "part.view"))
    assert client.get(url).status_code == 403


def test_the_chosen_suggestion_is_proposed(client, ada, parts):
    mpn(ada, "SAME-1", "Vishay")
    second = mpn(ada, "SAME-1", "Yageo")
    client.force_login(ada)
    url = "/parts/1102-001/mpns/"
    assert "Several MPNs" in client.post(url, {"mpn": "SAME-1"}, follow=True).content.decode()
    client.post(url, {"mpn": "SAME-1", "item": second.pk})
    assert ApprovedSource.objects.get().manufacturer_part == second
    assert client.post(url, {"mpn": "SAME-1", "item": "x"}).status_code == 404


def test_edit_page_warns_about_outdated_input(client, ada):
    item = mpn(ada)
    client.force_login(ada)
    data = {"manufacturer": "Vishay", "mpn": "CRCW0603", "description": "mine", "reason": "Typo"}
    data["rohs"] = "unknown"
    url = reverse("mpn_edit", args=[item.pk])
    assert client.post(url, {**data, "version": 1}).status_code == 302
    assert "Someone changed this" in client.post(url, {**data, "version": 1}).content.decode()


def test_status_is_part_of_editing(client, ada):
    item = mpn(ada)
    client.force_login(ada)
    url = reverse("mpn_edit", args=[item.pk])
    same = {"manufacturer": "Vishay", "mpn": item.mpn, "rohs": "unknown", "version": 1}

    def post(**changes):
        answer = client.post(url, {**same, "status": item.status, **changes})
        item.refresh_from_db()
        return answer.content.decode() if answer.status_code == 200 else "saved"

    assert "Say where you checked" in post(status="active")
    assert "last order date" in post(status="last_buy", source="Website")
    assert post(status="active", source="Website") == "saved"  # no reason needed
    assert (item.status, item.version) == ("active", 1)
    first = item.checked_at
    assert post(source="Website again") == "saved"  # the same status was checked again
    assert item.checked_at > first and item.status_history.count() == 2
    assert "Say why" in post(description="Chip")
    assert item.description == "" and item.status_history.count() == 2
    assert post(description="Chip", reason="Was empty") == "saved"
    assert item.description == "Chip" and item.status_history.count() == 2
    same["description"] = "Chip"
    day = {"status": "last_buy", "last_buy_date": "2027-05-01", "source": "Letter", "version": 2}
    assert post(**day) == "saved" and str(item.last_buy_date) == "2027-05-01"
    assert post(status="active", source="Website", last_buy_date="2027-05-01", version=2) == "saved"
    assert item.last_buy_date is None


def test_custom_made_parts(client, ada, parts):
    item, other = mpn(ada, "XFMR-1", "Wuerth"), mpn(ada, "STANDARD-1")
    services.propose_source(ada, parts[0], item)
    client.force_login(ada)
    url = reverse("mpn_edit", args=[item.pk])
    data = {"manufacturer": "Wuerth", "mpn": item.mpn, "rohs": "unknown", "status": "unknown"}
    data |= {"custom_made": "on", "version": 1}
    assert "Say why" in client.post(url, data).content.decode()
    assert client.post(url, {**data, "reason": "Our transformer"}).status_code == 302
    item.refresh_from_db()
    assert item.custom_made and not other.custom_made
    event = AuditEvent.objects.filter(action="mpn.changed").latest("at")
    assert (event.before["custom_made"], event.after["custom_made"]) == ("No", "Yes")

    shown = client.get(reverse("mpn_detail", args=[item.pk])).content.decode()
    assert "to our specification" in shown and "Distributor prices" not in shown
    assert "Custom made" in client.get("/parts/1102-001/").content.decode()
    custom = client.get("/mpns/", {"made": "custom"}).content.decode()
    assert "XFMR-1" in custom and "STANDARD-1" not in custom
    standard = client.get("/mpns/", {"made": "standard"}).content.decode()
    assert "XFMR-1" not in standard and "STANDARD-1" in standard


def test_viewer_only_reads(client, make_user, ada, parts):
    item = mpn(ada)
    link = services.propose_source(ada, parts[0], item)
    page = reverse("mpn_detail", args=[item.pk])
    client.force_login(make_user("viewer", "part.view"))
    for url in (page, "/mpns/", "/sustaining/", "/manufacturers/", "/parts/1102-001/"):
        assert client.get(url).status_code == 200
    assert client.post(reverse("mpn_edit", args=[item.pk]), {"status": "active"}).status_code == 403
    assert client.post("/parts/1102-002/mpns/", {"mpn": item.mpn}).status_code == 403
    assert client.post(reverse("source_remove", args=[link.pk])).status_code == 403
    approve_it = {"version": 1, "answer": "approve"}
    assert client.post(reverse("review", args=["use", link.pk]), approve_it).status_code == 403
    assert client.get("/mpns/new/").status_code == 403
    client.force_login(make_user("nobody"))
    assert client.get(page).status_code == 403


def test_lists_are_sorted(client, ada):
    for number in ("B2", "C3", "A1"):
        mpn(ada, number, f"Maker {number}")
        Category.objects.create(code=f"110{number[1]}", name=number)
    client.force_login(ada)
    for url in ("/mpns/", "/manufacturers/", "/categories/"):
        text = client.get(url).content.decode().split("<main")[1]
        assert text.index("A1") < text.index("B2") < text.index("C3"), url


# --- Discarding


def test_an_mpn_draft_can_be_discarded_and_restored(client, ada, make_user, parts):
    item = services.create_mpn(ada, manufacturer="Vishay", mpn="TYPO-1", confirmed=True)
    client.force_login(ada)
    page = reverse("mpn_detail", args=[item.pk])
    assert reverse("review_discard", args=["mpn", item.pk]) in client.get(page).text
    with pytest.raises(ValidationError, match="Say why"):
        services.discard_mpn(ada, item, item.version, note="")
    sent = {"version": item.version, "note": "Wrong number"}
    answer = client.post(reverse("review_discard", args=["mpn", item.pk]), sent)
    assert answer["Location"] == page
    item.refresh_from_db()
    assert item.state == "discarded" and "Restore" in client.get(page).text
    assert "TYPO-1" not in client.get(reverse("mpn_list")).text
    assert "TYPO-1" in client.get(reverse("mpn_list"), {"status": "discarded"}).text
    assert not services.check_due(ManufacturerPart.objects.all()).exists()
    with pytest.raises(ValidationError, match="was discarded. Restore it"):
        services.create_mpn(ada, manufacturer="Vishay", mpn="TYPO-1", confirmed=True)
    with pytest.raises(ValidationError, match="Restore it"):
        services.set_status(ada, item, status=Status.ACTIVE, source="Website")
    with pytest.raises(ValidationError, match="not approved"):
        services.propose_source(ada, parts[0], item)
    assert client.get(reverse("mpn_edit", args=[item.pk])).status_code == 302

    client.post(reverse("mpn_restore", args=[item.pk]), {"version": item.version})
    item.refresh_from_db()
    assert item.state == "draft"
    actions = AuditEvent.objects.filter(entity_id=str(item.pk)).order_by("at")
    assert list(actions.values_list("action", "reason"))[-2:] == [
        ("mpn.discarded", "Wrong number"),
        ("mpn.restored", ""),
    ]
    with pytest.raises(PermissionDenied):
        services.discard_mpn(make_user("eve", "part.view"), item, item.version, note="No")
    with pytest.raises(Outdated):
        services.discard_mpn(ada, ready(item), item.version, note="Approved ones stay")
