import hashlib
from dataclasses import dataclass, field

from files import blobs
from files.models import StoredFile

PREFIX = "blobs/"
CHUNK = 1024 * 1024


def key_for(sha256):
    return f"{PREFIX}{sha256[:2]}/{sha256[2:4]}/{sha256}"


def _digest(stream):
    digest, size = hashlib.sha256(), 0
    while chunk := stream.read(CHUNK):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def store(stream):
    """Store a seekable binary stream once, whatever its name, and return its record.

    The object is written before the record. A crash can leave an unused object,
    never a record without its object.
    """
    stream.seek(0)
    sha256, size = _digest(stream)
    key = key_for(sha256)
    known = StoredFile.objects.filter(pk=sha256).first()
    if known and blobs.exists(key):
        return known
    blobs.save(key, stream)
    stored, _ = StoredFile.objects.get_or_create(pk=sha256, defaults={"size": size})
    return stored


def open_file(stored):
    return blobs.open_read(key_for(stored.sha256))


@dataclass
class Report:
    checked: int = 0
    missing: list = field(default_factory=list)
    damaged: list = field(default_factory=list)
    unused: list = field(default_factory=list)

    @property
    def healthy(self):
        return not self.missing and not self.damaged


def verify(read_content=True):
    """Compare records with storage. Changes nothing."""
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
                if _digest(stream) != (stored.sha256, stored.size):
                    report.damaged.append(stored.sha256)
        present.discard(key)
    report.unused = sorted(present)
    return report
