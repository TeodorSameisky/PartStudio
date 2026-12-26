"""The packages for the package manager of the EDA tool.

The worker builds a new one after every approval. All of it can be made again at any time, so only
the latest few are kept, and no backup needs them.
"""

from datetime import datetime, timedelta
from tempfile import TemporaryFile
from typing import IO

from django.utils import timezone

from partstudio.domain.cad.kicad.package import write_package
from partstudio.domain.cad.models import Package, Tool
from partstudio.domain.cad.published import published
from partstudio.platform.files import blobs
from partstudio.platform.files.store import digest

PREFIX = "packages/"
KEPT = 3  # somebody may still be loading an earlier one


def latest_package(tool: str = Tool.KICAD) -> Package | None:
    return Package.objects.filter(tool=tool).first()


def open_package(package: Package) -> IO[bytes]:
    """Raises FileNotFoundError if it is not kept any more."""
    return blobs.open_read(_key(package.tool, package.version))


def build_package(tool: str = Tool.KICAD) -> Package | None:
    """Nothing happens if nothing was approved since the last one."""
    now = timezone.now()
    library, last = published(tool), latest_package(tool)
    if library.is_empty:
        return None
    if last and last.contents == library.checksum and blobs.exists(_key(tool, last.version)):
        return None
    version = _next_version(last.version if last else "")
    with TemporaryFile() as stream:
        installed = write_package(
            stream, version, library.read_symbols(), library.read_footprints()
        )
        stream.seek(0)
        sha256, size = digest(stream)
        blobs.save(_key(tool, version), stream)
    package = Package.objects.create(
        tool=tool,
        version=version,
        made_at=now,
        contents=library.checksum,
        symbols=len(library.symbols),
        footprints=len(library.footprints),
        sha256=sha256,
        size=size,
        installed_size=installed,
    )
    kept = {_key(tool, one.version) for one in Package.objects.filter(tool=tool)[:KEPT]}
    for key in blobs.keys(f"{PREFIX}{tool}/") - kept:
        blobs.delete(key)
    return package


def _key(tool: str, version: str) -> str:
    return f"{PREFIX}{tool}/{version}.zip"


def _next_version(last: str) -> str:
    """The time (UTC), such as 2026.12.251708. KiCad only installs what is higher.

    A counter would start again from an old number if somebody restores a backup.
    """
    at = timezone.now()
    while last and _numbers(_version(at)) <= _numbers(last):  # the second one in this minute
        at += timedelta(minutes=1)
    return _version(at)


def _version(at: datetime) -> str:
    return f"{at.year}.{at.month}.{at.day}{at:%H%M}"


def _numbers(version: str) -> list[int]:
    return [int(number) for number in version.split(".")]
