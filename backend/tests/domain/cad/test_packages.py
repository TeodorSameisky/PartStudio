"""The package that KiCad installs."""

import io
import json
from datetime import UTC, datetime
from zipfile import ZipFile

import pytest
from django.utils import timezone
from procrastinate.contrib.django.models import ProcrastinateJob

from partstudio.domain.cad import packages
from partstudio.domain.cad.kicad.symbols import read_library
from partstudio.domain.cad.models import Package
from partstudio.domain.cad.packages import build_package, latest_package, open_package
from partstudio.platform.files import blobs
from tests import world

SYMBOLS, FOOTPRINT = "symbols/PartStudio.kicad_sym", "footprints/PartStudio.pretty/{}.kicad_mod"


@pytest.fixture
def library(ada, ben, part):
    """A symbol and a footprint, approved."""
    world.cad_for(ada, ben, part)


def opened(package):
    with open_package(package) as stream:
        return ZipFile(io.BytesIO(stream.read()))


def test_what_kicad_finds_in_it(library, settings):
    package = build_package()
    assert (package.symbols, package.footprints) == (1, 1)
    content = opened(package)
    assert content.namelist() == ["metadata.json", SYMBOLS, FOOTPRINT.format("R_0603")]
    assert list(read_library(content.read(SYMBOLS)).texts) == ["R"]
    assert b"embedded_files" in content.read(FOOTPRINT.format("R_0603"))  # the 3D model
    details = json.loads(content.read("metadata.json"))
    assert details["identifier"] == "partstudio.library" and details["type"] == "library"
    assert details["versions"] == [
        {"version": package.version, "status": "stable", "kicad_version": "11.0"}
    ]
    assert package.installed_size == sum(entry.file_size for entry in content.infolist())


def test_drafts_are_not_in_it(ada, library):
    first = build_package()
    world.next_footprint(ada)
    assert build_package() is None
    assert latest_package() == first


def test_a_new_one_only_if_something_was_approved(ada, ben, library):
    first = build_package()
    assert build_package() is None
    world.approve_it(ada, ben, world.next_footprint(ada))
    second = build_package()
    assert latest_package() == second and second.contents != first.contents
    assert numbers(second) > numbers(first)


def numbers(package):
    return [int(number) for number in package.version.split(".")]


def test_nothing_is_built_of_an_empty_library(db):
    assert build_package() is None and latest_package() is None


def test_the_same_library_gives_the_same_file(library, monkeypatch):
    first = build_package()
    Package.objects.all().delete()
    monkeypatch.setattr(packages, "_next_version", lambda last: first.version)
    assert build_package().sha256 == first.sha256


def test_only_the_latest_are_kept(ada, ben, library):
    built = [build_package()]
    for number in range(3, 6):
        pads = [str(pad) for pad in range(1, number + 1)]
        world.approve_it(ada, ben, world.next_footprint(ada, pads=pads))
        built.append(build_package())
    assert blobs.keys("packages/") == {f"packages/kicad/{one.version}.zip" for one in built[1:]}
    with pytest.raises(FileNotFoundError):
        open_package(built[0])


def test_a_lost_file_is_made_again(library):
    """After a backup was restored, for example, because packages are in none."""
    first = build_package()
    blobs.delete(f"packages/kicad/{first.version}.zip")
    again = build_package()
    assert again.contents == first.contents and numbers(again) > numbers(first)
    assert opened(again).testzip() is None


def test_versions_only_go_up(monkeypatch):
    now = datetime(2026, 12, 5, 17, 8, 30, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    assert packages._next_version("") == "2026.12.51708"
    assert packages._next_version("2026.12.51707") == "2026.12.51708"
    assert packages._next_version("2026.12.51708") == "2026.12.51709"  # in the same minute
    assert packages._next_version("2026.12.51759") == "2026.12.51800"  # the clock was changed


def test_every_approval_asks_for_a_new_package(ada, ben, part):
    draft = world.new_cad(ada, part)

    def asked():
        return set(ProcrastinateJob.objects.values_list("task_name", flat=True))

    assert "cad.package" not in asked()
    world.approve_it(ada, ben, draft)
    assert {"cad.package", "cad.git"} <= asked()
