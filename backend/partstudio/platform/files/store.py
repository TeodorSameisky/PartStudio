"""Store each content once, under its checksum, and prove that nothing got lost."""

import hashlib
from dataclasses import dataclass, field
from typing import IO

from partstudio.core.errors import Invalid
from partstudio.platform.files import blobs
from partstudio.platform.files.models import StoredFile

PREFIX = "blobs/"
CHUNK = 1024 * 1024
MEGABYTE = 1024 * 1024


def key_for(sha256: str) -> str:
    return f"{PREFIX}{sha256[:2]}/{sha256[2:4]}/{sha256}"


def digest(stream: IO[bytes]) -> tuple[str, int]:
    """Checksum and size of what is left in the stream."""
    checksum, size = hashlib.sha256(), 0
    while chunk := stream.read(CHUNK):
        checksum.update(chunk)
        size += len(chunk)
    return checksum.hexdigest(), size


def store(stream: IO[bytes]) -> StoredFile:
    """Store a seekable binary stream and return its record.

    The object is written before the record. A crash can leave an unused object, but never a
    record without its object. Call it before the transaction that uses the file, because a large
    one takes time. In a transaction that fails, it leaves an unused object like a crash.
    """
    stream.seek(0)
    sha256, size = digest(stream)
    key = key_for(sha256)
    known = StoredFile.objects.filter(pk=sha256).first()
    if known and blobs.exists(key):
        return known
    blobs.save(key, stream)
    stored, _ = StoredFile.objects.get_or_create(pk=sha256, defaults={"size": size})
    return stored


def open_file(stored: StoredFile) -> IO[bytes]:
    return blobs.open_read(key_for(stored.sha256))


def size_of(stream: IO[bytes]) -> int:
    size = stream.seek(0, 2)
    stream.seek(0)
    return size


def limit_size(stream: IO[bytes], megabytes: int, what: str) -> None:
    if size_of(stream) > megabytes * MEGABYTE:
        raise Invalid(f"{what} can have at most {megabytes} MB.")


@dataclass
class Report:
    checked: int = 0
    missing: list[str] = field(default_factory=list)
    damaged: list[str] = field(default_factory=list)
    unused: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return not self.missing and not self.damaged

    def __str__(self) -> str:
        return (
            f"{self.checked} checked, {len(self.missing)} missing, "
            f"{len(self.damaged)} damaged, {len(self.unused)} unused"
        )


def verify(*, read_content: bool = True) -> Report:
    """Compare the records with the storage. Changes nothing."""
    report = Report()
    # Listed before the records, so a file stored meanwhile is not called unused.
    present = blobs.keys(PREFIX)
    for stored in StoredFile.objects.order_by("pk").iterator():
        report.checked += 1
        key = key_for(stored.sha256)
        if key not in present and not blobs.exists(key):
            report.missing.append(stored.sha256)
        elif read_content:
            with blobs.open_read(key) as stream:
                if digest(stream) != (stored.sha256, stored.size):
                    report.damaged.append(stored.sha256)
        present.discard(key)
    report.unused = sorted(present)
    return report
