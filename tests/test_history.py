import re

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from audit.labels import LABELS
from audit.models import COPIES, record
from audit.search import find_events
from parts import services as parts
from parts.models import Category
from sources import services as sources
from sources.history import mpn_history, part_history
from sources.models import Status
from tests.helpers import ready, use


@pytest.fixture
def ada(make_user):
    return make_user("ada", "part.view", "part.draft", "part.submit", "source.draft")


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "part.approve", "source.approve")


@pytest.fixture
def part(ada):
    category = Category.objects.create(code="1102", name="Resistors")
    return parts.create_part(ada, category, description="10k")


@pytest.fixture
def item(ada):
    return ready(sources.create_mpn(ada, manufacturer="Vishay", mpn="CRCW0603", confirmed=True))


def told(events):
    """Oldest first: action, who, why."""
    return [(e.action, e.actor_label, e.reason) for e in reversed(events)]


def approve(ada, ben, part, note=""):
    revision = part.revisions.first()
    revision = parts.submit(ada, revision, revision.version)
    return parts.approve(ben, revision, revision.version, note=note)


def test_part_history_tells_what_who_and_why(ada, ben, part):
    approve(ada, ben, part, note="Checked against the datasheet")
    draft = parts.start_revision(ada, part, change_reason="Tolerance was missing")
    parts.edit_draft(ada, draft, 1, description="10k 1%", notes="")
    approve(ada, ben, part)
    events = part_history(part)
    assert told(events) == [
        ("part.created", "ada", ""),
        ("revision.submitted", "ada", ""),
        ("revision.approved", "ben", "Checked against the datasheet"),
        ("revision.started", "ada", "Tolerance was missing"),
        ("revision.edited", "ada", "Tolerance was missing"),
        ("revision.submitted", "ada", ""),
        ("revision.approved", "ben", ""),
    ]
    # The approval shows the difference to the previously approved revision.
    assert sorted(events[0].changes) == [("description", "10k", "10k 1%"), ("revision", "1", "2")]


def test_a_new_revision_shows_no_changes_until_something_changes(ada, ben, part):
    approve(ada, ben, part)
    draft = parts.start_revision(ada, part, change_reason="Maybe")
    draft = parts.edit_draft(ada, draft, draft.version, description="10k", notes="")
    parts.withdraw(ada, draft, draft.version, note="Not needed")
    events = part_history(part)
    assert [event.action for event in events[:3]] == [
        "revision.withdrawn",
        "revision.started",
        "revision.approved",
    ]
    assert [event.changes for event in events[:3]] == [[], [], []]
    assert events[1].after["description"] == "10k"  # still recorded
    # Only creating the part introduced this text.
    assert [event.action for event in find_events(query="10k")] == ["part.created"]


def test_mpn_history_tells_what_who_and_why(ada, ben, part, item):
    details = {"manufacturer": "Vishay", "mpn": "CRCW0603", "datasheet_url": "", "notes": ""}
    sources.update_mpn(ada, item, item.version, description="Chip", reason="Was empty", **details)
    sources.set_status(ada, item, status=Status.ACTIVE, source="vishay.com")
    approve(ada, ben, part)
    link = sources.propose_source(ada, part, item, reason="Second source")
    sources.approve_source(ben, link, note="Fits")
    sources.remove_source(ben, link, note="Solder problems")
    sources.update_manufacturer(ada, item.manufacturer, name="Vishay Dale", reason="New name")
    assert told(mpn_history(item)) == [
        ("mpn.created", "ada", ""),
        ("mpn.changed", "ada", "Was empty"),
        ("mpn.status", "ada", "vishay.com"),
        ("source.proposed", "ada", "Second source"),
        ("source.approved", "ben", "Fits"),
        ("source.removed", "ben", "Solder problems"),
        ("manufacturer.changed", "ada", "New name"),
    ]


def test_status_change_uses_readable_names(ada, item):
    sources.set_status(ada, item, status=Status.NRND, source="vishay.com")
    changes = mpn_history(item)[0].changes
    assert changes == [("status", "Unknown", "Not recommended for new designs")]


def test_part_history_has_status_checks_only_while_the_mpn_was_listed(ada, ben, part, item):
    def check(source):
        sources.set_status(ada, item, status=Status.ACTIVE, source=source)

    check("before")
    link = use(ada, ben, part, item)
    check("during")
    sources.remove_source(ben, link, note="Gone")
    check("after")
    seen = [event.reason for event in part_history(part).filter(action="mpn.status")]
    assert seen == ["during"]


def test_histories_do_not_mix(ada, part, item):
    other = parts.create_part(ada, part.category, description="Other")
    second = sources.create_mpn(ada, manufacturer="Vishay", mpn="OTHER", confirmed=True)
    sources.propose_source(ada, other, ready(second))
    assert [event.action for event in part_history(part)] == ["part.created"]
    assert [event.action for event in mpn_history(item)] == ["mpn.created"]


def test_changing_details_needs_a_reason(ada, item):
    details = {"mpn": "CRCW0603", "description": "x", "datasheet_url": "", "notes": ""}
    with pytest.raises(ValidationError, match="why"):
        sources.update_mpn(ada, item, 1, manufacturer="Vishay", reason=" ", **details)
    with pytest.raises(ValidationError, match="why"):
        sources.update_manufacturer(ada, item.manufacturer, name="V", reason="")


def test_saving_without_a_change_adds_nothing(ada, item):
    details = {"mpn": "CRCW0603", "description": "", "datasheet_url": "", "notes": ""}
    sources.update_mpn(ada, item, 1, manufacturer="Vishay", reason="Nothing", **details)
    assert mpn_history(item).count() == 1


def test_history_on_the_pages(client, make_user, ada, part, item):
    link = sources.propose_source(ada, part, item, reason="Second <b>source</b>")
    client.force_login(make_user("viewer", "part.view"))
    for name, key in (("part", part.kpn), ("mpn", link.manufacturer_part_id)):
        url = reverse(f"{name}_history", args=[key])
        page = client.get(url).content.decode()
        assert "MPN proposed for use" in page and "Second &lt;b&gt;source" in page, url
        # The page itself only links to it.
        page = client.get(reverse(f"{name}_detail", args=[key])).content.decode()
        assert f'href="{url}"' in page and "MPN proposed for use" not in page
    client.force_login(make_user("nobody"))
    assert client.get(reverse("part_history", args=[part.kpn])).status_code == 403
    assert client.get(reverse("mpn_history", args=[item.pk])).status_code == 403


def test_withdrawing_on_the_page_keeps_the_reason(client, ada, part):
    client.force_login(ada)
    url = reverse("review_discard", args=["part", part.revisions.get().pk])
    client.post(url, {"version": 1})
    assert part.revisions.get().is_open
    client.post(url, {"version": 1, "note": "Duplicate of 1102-007"})
    assert told(part_history(part))[-1] == ("revision.withdrawn", "ada", "Duplicate of 1102-007")


def test_every_recorded_action_has_a_readable_name(settings):
    code = "".join(
        (settings.BASE_DIR / path).read_text(encoding="utf-8")
        for path in (
            "accounts/services.py",
            "parts/services.py",
            "parts/parameters.py",
            "sources/services.py",
            "prices/services.py",
            "products/services.py",
        )
    )
    used = set(re.findall(r'"([a-z_]+\.[a-z_]+)"', code))
    assert used and used <= set(LABELS)


def test_the_database_knows_which_events_are_copies(ada):
    """The function that writes the searchable text has its own list of them."""
    for action in (*COPIES, "part.created"):
        record(ada, action, ada, after={"description": "Unusual"})
    assert [event.action for event in find_events(query="unusual")] == ["part.created"]
    record(ada, "part.edited", ada, before={"unit_name": "Ohm"}, after={"unit_name": "Volt"})
    for query in ("ohm", "VOLT", "unit name", str(ada)):
        assert "part.edited" in [event.action for event in find_events(query=query)]
