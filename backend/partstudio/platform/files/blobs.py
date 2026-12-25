"""The only code that talks to object storage. Works with S3, Azure and a folder."""

from pathlib import Path
from typing import IO

from django.core.files.base import File
from django.core.files.storage import FileSystemStorage, Storage, storages
from storages.backends.azure_storage import AzureStorage
from storages.backends.s3 import S3Storage


def _storage() -> Storage:
    return storages["blobs"]


def save(key: str, stream: IO[bytes]) -> None:
    """Write or replace an object."""
    stream.seek(0)
    saved = _storage().save(key, File(stream))
    if saved != key:
        raise RuntimeError(f"Storage changed the name {key} to {saved}")


def open_read(key: str) -> IO[bytes]:
    """Open an object. Raises FileNotFoundError if it does not exist."""
    if not exists(key):
        raise FileNotFoundError(key)
    return _storage().open(key, "rb")


def exists(key: str) -> bool:
    return _storage().exists(key)


def delete(key: str) -> None:
    _storage().delete(key)


def keys(prefix: str) -> set[str]:
    """All object names below a prefix that ends in '/'."""
    storage = _storage()
    # django-storages lists differently per provider, so each is handled here.
    if isinstance(storage, S3Storage):
        return {item.key for item in storage.bucket.objects.filter(Prefix=prefix)}
    if isinstance(storage, AzureStorage):
        return set(storage.list_all(prefix.rstrip("/")))
    if isinstance(storage, FileSystemStorage):
        root = Path(storage.location)
        found = (root / prefix).rglob("*")
        return {path.relative_to(root).as_posix() for path in found if path.is_file()}
    raise NotImplementedError(type(storage))
