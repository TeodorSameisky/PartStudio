"""Sends stored files and pictures."""

from pathlib import PurePosixPath, PureWindowsPath
from typing import IO

from django.http import FileResponse, HttpResponse
from ninja import UploadedFile

from partstudio.core.errors import Invalid, Missing, Unavailable
from partstudio.platform.files.models import Picture, StoredFile
from partstudio.platform.files.store import open_file

# For what never changes under its address. Only the browser of this person may keep it.
KEPT = "private, max-age=31536000, immutable"

# Pictures that PartStudio has drawn itself. Opened alone, a browser puts them on a page with
# styles of its own.
DRAWN = {
    "Cache-Control": KEPT,
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'",
}


def _opened(stored: StoredFile) -> IO[bytes]:
    try:
        return open_file(stored)
    except FileNotFoundError as error:
        raise Unavailable("This file is missing in the storage. Tell an administrator.") from error


def send_file(stored: StoredFile, name: str) -> FileResponse:
    """Always a download with a neutral type, so no browser ever runs an uploaded file."""
    return FileResponse(
        _opened(stored), as_attachment=True, filename=name, content_type="application/octet-stream"
    )


def send_image(stored: StoredFile) -> FileResponse:
    """To be shown. Only for what `store_image` has drawn, never for a file as it was uploaded."""
    return FileResponse(
        _opened(stored), filename="image.webp", content_type="image/webp", headers=DRAWN
    )


def send_drawing(svg: bytes) -> HttpResponse:
    """A drawing that PartStudio makes from a file. All texts in it are escaped."""
    return HttpResponse(svg, content_type="image/svg+xml", headers=DRAWN)


def send_view(stored: StoredFile) -> FileResponse:
    """A 3D view that the worker has made."""
    return FileResponse(_opened(stored), content_type="model/gltf-binary", headers=DRAWN)


def send_picture(picture: Picture | None, *, small: bool) -> HttpResponse:
    """The address contains the ID of the picture, so browsers may keep it for good."""
    if picture is None:
        raise Missing("There is no picture.")
    content = picture.thumbnail if small else picture.content
    return HttpResponse(bytes(content), content_type="image/webp", headers=DRAWN)


def content_of(upload: UploadedFile) -> IO[bytes]:
    if upload.file is None:
        raise Invalid("Choose a file.")
    return upload.file


def name_of(upload: UploadedFile) -> str:
    """The name without a folder, which some browsers send along."""
    name = PurePosixPath(PureWindowsPath(upload.name or "").name).name
    return name[-200:] or "file"
