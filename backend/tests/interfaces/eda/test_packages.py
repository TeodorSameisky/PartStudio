"""The repository for KiCad's Plugin and Content Manager."""

import hashlib
import io
import json
import re
from zipfile import ZipFile

import pytest

from partstudio.domain.cad.packages import build_package
from tests import world

ADDRESS = re.compile(r"^(https?://[^\s/$.?#].[^\s]*)$")  # that KiCad accepts


@pytest.fixture
def fetch(kicad, settings):
    """Follows a complete address, as KiCad does."""

    def get(address):
        assert ADDRESS.match(address)
        path = address.removeprefix(settings.BASE_URL)
        answer = kicad.client.get(path)  # without a header
        assert answer.status_code == 200, (address, answer.status_code)
        return b"".join(answer) if answer.streaming else answer.content

    return get


@pytest.fixture
def repository(kicad, fetch, settings):
    return lambda: json.loads(fetch(f"{settings.BASE_URL}/kicad/{kicad.key}/repository.json"))


def test_from_the_address_to_the_library(ada, ben, part, repository, fetch):
    world.cad_for(ada, ben, part)
    package = build_package()
    found = repository()
    assert (found["name"], found["schema_version"]) == ("PartStudio", 2)
    listed = fetch(found["packages"]["url"])
    assert hashlib.sha256(listed).hexdigest() == found["packages"]["sha256"]
    [offered] = json.loads(listed)["packages"]
    [version] = offered["versions"]
    assert version["version"] == package.version and version["kicad_version"] == "11.0"
    content = fetch(version["download_url"])
    assert hashlib.sha256(content).hexdigest() == version["download_sha256"]
    assert len(content) == version["download_size"]
    inside = ZipFile(io.BytesIO(content))
    assert "symbols/PartStudio.kicad_sym" in inside.namelist()
    # Inside, the package says the same about itself, but not where it was loaded from.
    own = json.loads(inside.read("metadata.json"))
    assert own["identifier"] == offered["identifier"]
    assert not [key for key in own["versions"][0] if key.startswith("download")]


def test_kicad_sees_that_something_is_new(ada, ben, part, repository, fetch):
    world.cad_for(ada, ben, part)
    build_package()
    before = repository()["packages"]
    assert repository()["packages"] == before
    world.approve_it(ada, ben, world.next_footprint(ada))
    build_package()
    after = repository()["packages"]
    assert after["url"] != before["url"] and after["sha256"] != before["sha256"]
    # Someone who has just read the first answer still gets the list that belongs to it.
    assert hashlib.sha256(fetch(before["url"])).hexdigest() == before["sha256"]


def test_an_empty_library_can_be_entered_already(repository, fetch):
    found = repository()["packages"]
    assert found["update_timestamp"] == 0
    assert json.loads(fetch(found["url"])) == {"packages": []}


def test_it_is_small_enough_for_kicad(ada, ben, part, repository):
    """KiCad stops reading a repository after 20 kB. The list of packages may be larger."""
    world.cad_for(ada, ben, part)
    build_package()
    assert len(json.dumps(repository(), indent=2)) < 2000


def test_unknown_versions(kicad, fetch):
    for name in ("packages-2026.1.1.json", "PartStudio-2026.1.1.zip"):
        assert kicad.client.get(f"/kicad/{kicad.key}/{name}").status_code == 404
