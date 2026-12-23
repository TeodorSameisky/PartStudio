"""The same tests run on every storage backend."""

import hashlib
import io
import os
import uuid

import pytest
from django.core.files.storage import storages
from django.core.management import CommandError, call_command

from files import blobs, services
from files.models import StoredFile

CONTENT = b"(footprint R_0603)" * 1000


def options_for(backend, tmp_path):
    name = f"test-{uuid.uuid4()}"
    if backend == "folder":
        return "django.core.files.storage.FileSystemStorage", {
            "location": tmp_path,
            "allow_overwrite": True,
        }
    variable = {"s3": "TEST_S3_ENDPOINT_URL", "azure": "TEST_AZURE_CONNECTION_STRING"}[backend]
    address = os.environ.get(variable)
    if not address:
        if os.environ.get("REQUIRE_ALL_STORAGE"):
            pytest.fail(f"{variable} is not set")
        pytest.skip(f"{variable} is not set")
    if backend == "s3":
        return "storages.backends.s3.S3Storage", {
            "endpoint_url": address,
            "bucket_name": name,
            "access_key": os.environ["TEST_S3_ACCESS_KEY"],
            "secret_key": os.environ["TEST_S3_SECRET_KEY"],
            "region_name": "us-east-1",
            "addressing_style": "path",
            "signature_version": "s3v4",
            "file_overwrite": True,
            "max_memory_size": 2 * 1024 * 1024,
        }
    return "storages.backends.azure_storage.AzureStorage", {
        "connection_string": address,
        "azure_container": name,
        "overwrite_files": True,
    }


@pytest.fixture(params=["folder", "s3", "azure"])
def storage(request, settings, tmp_path, db):
    backend, options = options_for(request.param, tmp_path)
    settings.STORAGES = {**settings.STORAGES, "blobs": {"BACKEND": backend, "OPTIONS": options}}
    current = storages["blobs"]
    if request.param == "s3":
        current.bucket.create()
    if request.param == "azure":
        current.client.create_container()
    yield current
    if request.param == "s3":
        current.bucket.objects.all().delete()
        current.bucket.delete()
    if request.param == "azure":
        current.client.delete_container()


def test_store_and_read(storage):
    stored = services.store(io.BytesIO(CONTENT))
    assert stored.sha256 == hashlib.sha256(CONTENT).hexdigest()
    assert stored.size == len(CONTENT)
    with services.open_file(stored) as stream:
        assert stream.read() == CONTENT


def test_same_content_is_stored_once(storage):
    first, second = services.store(io.BytesIO(CONTENT)), services.store(io.BytesIO(CONTENT))
    assert first == second
    assert StoredFile.objects.count() == 1
    assert blobs.keys(services.PREFIX) == {services.key_for(first.sha256)}


def test_empty_and_large_files(storage):
    for content in (b"", os.urandom(9 * 1024 * 1024)):
        with services.open_file(services.store(io.BytesIO(content))) as stream:
            assert stream.read() == content
            if hasattr(stream.file, "_rolled"):  # large ones are not kept in memory
                assert stream.file._rolled == bool(content)
    assert services.verify().healthy


def test_verify_finds_missing_damaged_and_unused(storage):
    good, gone, bad = (services.store(io.BytesIO(text)) for text in (b"good", b"gone", b"bad"))
    blobs.delete(services.key_for(gone.sha256))
    blobs.save(services.key_for(bad.sha256), io.BytesIO(b"BAD"))
    unused = services.key_for("0" * 64)
    blobs.save(unused, io.BytesIO(b"left over"))

    report = services.verify()
    assert report.checked == 3
    assert (report.missing, report.damaged) == ([gone.sha256], [bad.sha256])
    assert report.unused == [unused]
    assert services.verify(read_content=False).damaged == []
    with pytest.raises(CommandError, match="1 missing, 1 damaged, 1 unused"):
        call_command("verify_files")


def test_storing_again_repairs_a_missing_file(storage):
    stored = services.store(io.BytesIO(CONTENT))
    blobs.delete(services.key_for(stored.sha256))
    with pytest.raises(FileNotFoundError):
        services.open_file(stored)
    services.store(io.BytesIO(CONTENT))
    assert services.verify().healthy


def test_failed_upload_leaves_no_record(storage, monkeypatch):
    def fail(*args):
        raise OSError("storage is down")

    monkeypatch.setattr(blobs, "save", fail)
    with pytest.raises(OSError):
        services.store(io.BytesIO(CONTENT))
    assert not StoredFile.objects.exists()


def test_check_storage_command(storage, capsys):
    call_command("check_storage")
    assert "Storage works." in capsys.readouterr().out
    assert blobs.keys("checks/") == set()
