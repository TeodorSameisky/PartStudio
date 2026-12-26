"""A copy of the approved library in a Git repository, for example on GitHub.

Only PartStudio writes there. The repository has a readable history, it is a copy outside of
PartStudio, and later KiCad's Design Workspace can read it.

Nothing is checked out: PartStudio asks the repository which files it has, and sends one commit
with those that are different.
"""

import base64
import hashlib
import os
import subprocess
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from tempfile import TemporaryDirectory, TemporaryFile
from typing import IO

from django.conf import settings
from django.utils import timezone

from partstudio.core.programs import environment
from partstudio.domain.cad.kicad.package import (
    FOOTPRINTS,
    SYMBOLS,
    footprint_path,
    symbol_path,
)
from partstudio.domain.cad.published import Published, published

PATIENCE = 600  # seconds for one command
AUTHOR = "PartStudio <noreply@partstudio.invalid>"
_CERTIFICATES = ("SSL_CERT_FILE", "SSL_CERT_DIR")
_PROXIES = ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy")

README = """\
# KiCad library

The approved symbols and footprints of PartStudio ({address}).

PartStudio writes this repository after every approval. Please change nothing here: the next
approval would undo it. New symbols and footprints are uploaded and reviewed in PartStudio.
"""


class GitFailed(Exception):
    """With what the program said."""


@dataclass(frozen=True)
class Copied:
    changes: list[str]
    commit: str


def copy_to_git() -> Copied | None:
    """Nothing happens if the repository has everything already."""
    library = published()
    with TemporaryDirectory(prefix="partstudio-git-") as folder:
        git = _Git(folder)
        git("init", "--quiet", "--bare", ".")
        git("remote", "add", "origin", settings.KICAD_GIT_URL)
        branch = f"refs/heads/{settings.KICAD_GIT_BRANCH}"
        before = _fetch(git, branch)
        there = _files_in(git, before) if before else {}
        with TemporaryFile() as commit:
            changes = _write_commit(commit, branch, before, there, library)
            if not changes:
                return None
            commit.seek(0)
            git("fast-import", "--quiet", "--force", given=commit)
        git("push", "--quiet", "origin", f"{branch}:{branch}")
        return Copied(changes, git("rev-parse", branch).decode().strip())


def _fetch(git: "_Git", branch: str) -> str:
    """The latest commit without its files, or nothing if the repository is empty."""
    if not git("ls-remote", "origin", branch).strip():
        return ""
    git("fetch", "--quiet", "--no-tags", "--depth=1", "--filter=blob:none", "origin", branch)
    return git("rev-parse", "FETCH_HEAD").decode().strip()


def _files_in(git: "_Git", commit: str) -> dict[str, str]:
    """The files that belong to PartStudio, with the checksum that Git gives them."""
    found = {}
    for line in git("ls-tree", "-r", "-z", commit).decode().split("\0"):
        if line:
            details, _, path = line.partition("\t")
            if path == "README.md" or path.startswith((SYMBOLS, FOOTPRINTS)):
                found[path] = details.split()[2]
    return found


def _wanted(library: Published) -> Iterator[tuple[str, str, bytes]]:
    """Every file with a name for people."""
    readme = README.format(address=settings.BASE_URL)
    yield "README.md", "the description", readme.encode()
    for symbol in library.read_symbols():
        yield symbol_path(symbol.name), f"symbol {symbol.name}", symbol.content
    for name, content in library.read_footprints():
        yield footprint_path(name), f"footprint {name}", content


def _write_commit(
    stream: IO[bytes], branch: str, before: str, there: Mapping[str, str], library: Published
) -> list[str]:
    """Write a commit for `git fast-import`. Returns what is different."""
    changes, files = [], dict(there)
    with TemporaryFile() as content_of_files:
        for path, name, content in _wanted(library):
            known = files.pop(path, "")
            if known == _checksum(content, known):
                continue
            changes.append(f"{'Change' if known else 'Add'} {name}")
            content_of_files.write(f"M 100644 inline {path}\n".encode() + _data(content))
        for path in files:
            changes.append(f"Remove {path}")
            content_of_files.write(f"D {path}\n".encode())
        if not changes:
            return []
        message = changes[0] if len(changes) == 1 else f"{len(changes)} changes of the library"
        if len(changes) > 1:
            message += "\n\n" + "\n".join(f"- {change}" for change in changes)
        now = int(timezone.now().timestamp())
        stream.write(f"commit {branch}\ncommitter {AUTHOR} {now} +0000\n".encode())
        stream.write(_data(f"{message}\n".encode()))
        if before:
            stream.write(f"from {before}\n".encode())
        content_of_files.seek(0)
        while piece := content_of_files.read(1024 * 1024):
            stream.write(piece)
    return changes


def _data(content: bytes) -> bytes:
    return b"data %d\n" % len(content) + content + b"\n"


def _checksum(content: bytes, like: str) -> str:
    """How Git names a file. Newer repositories use a longer checksum."""
    method = hashlib.sha256 if len(like) == 64 else hashlib.sha1
    return method(b"blob %d\0" % len(content) + content).hexdigest()


class _Git:
    """The program git in a folder of its own, without the settings of anybody."""

    def __init__(self, folder: str) -> None:
        self.folder = folder
        passed_on = environment(*_CERTIFICATES, *_PROXIES)
        given = {
            "http.followRedirects": "false",  # the token is only for this address
            "http.lowSpeedLimit": "1000",
            "http.lowSpeedTime": "60",
        }
        if settings.KICAD_GIT_TOKEN:
            access = f"{settings.KICAD_GIT_USER}:{settings.KICAD_GIT_TOKEN}"
            encoded = base64.b64encode(access.encode()).decode()
            given["http.extraHeader"] = f"Authorization: Basic {encoded}"
        # Settings given like this are neither in a file nor in the list of processes.
        for number, (name, value) in enumerate(given.items()):
            passed_on |= {f"GIT_CONFIG_KEY_{number}": name, f"GIT_CONFIG_VALUE_{number}": value}
        self.environment = passed_on | {
            "GIT_CONFIG_COUNT": str(len(given)),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https:http:file",
            "LC_ALL": "C",
        }

    def __call__(self, *arguments: str, given: IO[bytes] | None = None) -> bytes:
        try:
            # Everything here comes from this file and from the settings, nothing from people.
            done = subprocess.run(  # noqa: S603
                ["git", *arguments],  # noqa: S607
                cwd=self.folder,
                env=self.environment,
                stdin=given or subprocess.DEVNULL,
                capture_output=True,
                timeout=PATIENCE,
                check=False,
            )
        except FileNotFoundError as error:
            raise GitFailed("The program git is not installed.") from error
        except subprocess.TimeoutExpired as error:
            raise GitFailed(f"git {arguments[0]} took longer than {PATIENCE} seconds.") from error
        if done.returncode:
            said = done.stderr.decode(errors="replace").strip()
            if "could not read Username" in said:
                said = "The repository needs a token, see KICAD_GIT_TOKEN."
            raise GitFailed(f"git {arguments[0]}: {said[-500:] or 'failed without a reason'}")
        return done.stdout
