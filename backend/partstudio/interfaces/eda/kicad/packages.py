"""A repository for KiCad's Plugin and Content Manager, with one package: the library.

KiCad only fetches addresses and cannot sign in there, so the key of the computer is a part of
every address. It reads the repository when it starts, and the list of packages only if something
is new.
"""

import hashlib
import json
from typing import Any

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.urls import reverse

from partstudio.domain.cad.kicad.package import LIBRARY, describe_package
from partstudio.domain.cad.models import Package, Tool
from partstudio.domain.cad.packages import latest_package, open_package
from partstudio.interfaces.eda.kicad.access import opened_by_key
from partstudio.platform.connections.tool_keys import note_package

NONE = "none"  # in the address of the list as long as nothing is approved


@opened_by_key
def repository(request: HttpRequest, key: str) -> HttpResponse:
    package = latest_package()
    packages = {
        "url": _address("kicad-packages", key, package.version if package else NONE),
        "sha256": hashlib.sha256(_list(key, package)).hexdigest(),
        "update_timestamp": int(package.made_at.timestamp()) if package else 0,
    }
    if package:
        packages["update_time_utc"] = f"{package.made_at:%Y-%m-%d %H:%M:%S}"
    content = {
        "$schema": "https://go.kicad.org/pcm/schemas/v2",
        "schema_version": 2,
        "name": LIBRARY,
        "maintainer": {"name": "PartStudio", "contact": {"web": settings.BASE_URL}},
        "packages": packages,
    }
    return _json(json.dumps(content, indent=2).encode())


@opened_by_key
def package_list(request: HttpRequest, key: str, version: str) -> HttpResponse:
    """The version is in the address, so the list still fits its checksum if a new one comes."""
    return _json(_list(key, None if version == NONE else _find(version)))


@opened_by_key
def download(request: HttpRequest, key: str, version: str) -> FileResponse:
    package = _find(version)
    try:
        content = open_package(package)
    except FileNotFoundError as error:
        raise Http404 from error
    note_package(key, package.made_at)
    return FileResponse(
        content,
        as_attachment=True,
        filename=f"{LIBRARY}-{version}.zip",
        content_type="application/zip",
        headers={"Content-Length": str(package.size)},
    )


def _find(version: str) -> Package:
    package = Package.objects.filter(tool=Tool.KICAD, version=version).first()
    if package is None:
        raise Http404
    return package


def _list(key: str, package: Package | None) -> bytes:
    found: list[dict[str, Any]] = []
    if package:
        described = describe_package(package.version)
        described["versions"][0] |= {
            "download_url": _address("kicad-package", key, package.version),
            "download_sha256": package.sha256,
            "download_size": package.size,
            "install_size": package.installed_size,
        }
        found.append(described)
    return json.dumps({"packages": found}, indent=2).encode()


def _address(name: str, key: str, version: str) -> str:
    return settings.BASE_URL + reverse(name, kwargs={"key": key, "version": version})


def _json(content: bytes) -> HttpResponse:
    return HttpResponse(content, content_type="application/json")
