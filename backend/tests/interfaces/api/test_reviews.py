"""The inbox and everything people do with one record that is reviewed."""

import io

import pytest
from PIL import Image

from partstudio.core.context import working_through
from partstudio.domain.parts.avl import propose_mpn
from partstudio.platform.files import blobs
from partstudio.platform.files.store import key_for
from partstudio.platform.reviews.models import EntryImage
from tests import world
from tests.interfaces.api.client import Api
from tests.platform.test_pictures import drawing


@pytest.fixture
def address(draft_part) -> str:
    return f"/reviews/part_revision/{draft_part.shown.pk}"


def test_from_draft_to_approval(ada, ben, address) -> None:
    author, reviewer = Api(ada), Api(ben)
    found = author.get(address)
    assert found["state"] == "draft" and found["options"]["send"] is True
    assert found["item"] == "/parts/1102-001" and found["name"] and found["about"]
    people = author.get(f"{address}/candidates")
    assert [one["name"] for one in people["approvers"]] == ["ben"]
    sent = author.post_form(
        f"{address}/steps",
        {"action": "submit", "version": found["version"], "to": str(ben.pk), "text": "Please"},
    )
    assert sent["state"] == "in_review" and sent["reviewers"][0]["pending"] is True
    assert reviewer.get("/reviews/count") == {"waiting": 1}
    (item,) = reviewer.get("/reviews")["waiting"]
    assert item["asked"] is True and item["link"] == address and item["move"]["by"]["name"] == "ada"

    refused = reviewer.post_form(
        f"{address}/steps", {"action": "send_back", "version": sent["version"]}, expect=422
    )
    assert list(refused["fields"]) == ["text"]
    returned = reviewer.post_form(
        f"{address}/steps",
        {"action": "send_back", "version": sent["version"], "text": "Which size?"},
    )
    assert returned["state"] == "draft" and returned["move"]["text"] == "Which size?"
    (own,) = author.get("/reviews")["own"]
    assert own["move"]["step"] == "returned"
    commented = author.post_form(f"{address}/comments", {"text": "0603"})
    assert commented["conversation"][-1]["text"] == "0603"
    sent = author.post_form(
        f"{address}/steps", {"action": "submit", "version": returned["version"]}
    )
    old = {"action": "approve", "version": returned["version"]}
    assert reviewer.post_form(f"{address}/steps", old, expect=409)["code"] == "outdated"
    done = reviewer.post_form(
        f"{address}/steps", {"action": "approve", "version": sent["version"], "text": "Good"}
    )
    assert done["state"] == "approved" and done["decided_by"]["name"] == "ben"
    assert [one["step"] for one in done["conversation"]][-1] == "approved"
    assert reviewer.get("/reviews/count") == {"waiting": 0}


def test_reviewers_see_what_an_ai_client_prepared(ada, ben, part) -> None:
    item = world.approved_mpn(ada, ben, "NEW-1")
    with working_through("Claude Code"):
        use = propose_mpn(ada, part, item, reason="It fits")
    found = Api(ben).get(f"/reviews/mpn_use/{use.pk}")
    assert found["ai_clients"] == ["Claude Code"]
    said = [(one["author"]["name"], one["via"], one["text"]) for one in found["conversation"]]
    assert said == [("ada", "Claude Code", "It fits")]


def test_images_in_the_conversation(ada, ben, nobody, address) -> None:
    author, reviewer = Api(ada), Api(ben)
    images = [drawing((1200, 800), "PNG"), drawing((200, 100))]
    (entry,) = author.post_form(f"{address}/comments", {"images": images})["conversation"]
    assert entry["text"] == ""
    first, second = entry["images"]
    assert (first["width"], first["height"], second["width"]) == (1200, 800, 200)

    def shown(image, **query):
        response = reviewer.get(f"{address}/images/{image['id']}", **query)
        assert response["Content-Type"] == "image/webp"
        assert response["Content-Disposition"] == 'inline; filename="image.webp"'
        assert response["X-Content-Type-Options"] == "nosniff"
        assert "default-src 'none'" in response["Content-Security-Policy"]
        assert response["Cache-Control"] == "private, max-age=31536000, immutable"
        return Image.open(io.BytesIO(response.getvalue())).size

    assert shown(first) == (1200, 800) and shown(first, small="true") == (640, 427)
    assert shown(second) == shown(second, small="true") == (200, 100)
    Api(nobody).get(f"{address}/images/{first['id']}", expect=403)

    version = author.get(address)["version"]
    step = {"action": "submit", "version": version, "images": [drawing()]}
    sent = author.post_form(f"{address}/steps", step)
    assert len(sent["conversation"][-1]["images"]) == 1
    step = {"action": "approve", "version": sent["version"], "images": [drawing()]}
    done = reviewer.post_form(f"{address}/steps", step)
    assert done["state"] == "approved" and len(done["conversation"][-1]["images"]) == 1


def test_an_image_belongs_to_one_conversation(ada, address, resistors) -> None:
    author = Api(ada)
    said = author.post_form(f"{address}/comments", {"text": "Here", "images": [drawing()]})
    image = said["conversation"][0]["images"][0]["id"]
    other = world.new_part(ada, resistors, "Other").shown
    author.get(f"/reviews/part_revision/{other.pk}/images/{image}", expect=404)
    blobs.delete(key_for(EntryImage.objects.get().file_id))
    problem = author.get(f"{address}/images/{image}", expect=503)
    assert "missing in the storage" in problem["detail"]


def test_what_is_wrong_with_a_comment(ada, address) -> None:
    author = Api(ada)
    refused = author.post_form(f"{address}/comments", {"text": " "}, expect=422)
    assert refused["fields"] == {"text": ["Write a comment or add an image first."]}
    wrong = {"text": "Look", "images": [drawing(kind="GIF")]}
    refused = author.post_form(f"{address}/comments", wrong, expect=422)
    assert refused["fields"] == {"images": ["Image 1: Choose a JPEG, PNG or WebP picture."]}
    assert author.get(address)["conversation"] == []


def test_authors_cannot_approve_their_own_work(make_user, resistors) -> None:
    both = make_user("eve", "part.view", "part.draft", "part.submit", "part.approve")
    part = world.new_part(both, resistors, "Resistor")
    person, address = Api(both), f"/reviews/part_revision/{part.shown.pk}"
    sent = person.post_form(
        f"{address}/steps", {"action": "submit", "version": part.shown.version}, expect=0
    )
    assert sent["options"]["approve"] is False and sent["options"]["obstacle"]
    step = {"action": "approve", "version": sent["version"]}
    person.post_form(f"{address}/steps", step, expect=403)


def test_asking_more_people(ada, ben, viewer, address) -> None:
    author = Api(ada)
    version = author.get(address)["version"]
    author.post_form(f"{address}/steps", {"action": "submit", "version": version})
    asked = author.post(f"{address}/reviewers", {"person": str(viewer.pk)})
    assert [one["person"]["name"] for one in asked["reviewers"]] == ["viewer"]
    assert Api(viewer).get("/reviews/count") == {"waiting": 1}
    author.delete(f"{address}/reviewers/{viewer.pk}")
    assert author.get(address)["reviewers"] == []
    taken = author.post_form(f"{address}/steps", {"action": "take_back", "version": version + 1})
    assert taken["state"] == "draft"


def test_who_can_be_asked_about_something_new(ada, ben, viewer, nobody) -> None:
    found = Api(ada).get("/review-candidates/part_revision")
    assert [one["name"] for one in found["approvers"]] == ["ben"]
    assert "viewer" in [one["name"] for one in found["others"]]
    assert "ada" not in [one["name"] for one in found["others"]]
    Api(nobody).get("/review-candidates/part_revision", expect=403)
    Api(ada).get("/review-candidates/unknown", expect=404)


def test_a_record_of_another_kind_does_not_exist(ada, draft_part) -> None:
    Api(ada).get(f"/reviews/mpn/{draft_part.shown.pk}", expect=404)
