"""Links, pictures and paths in the documents lead somewhere, so nobody has to search for them."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
DOCUMENTS = [PROJECT / "README.md", *sorted((PROJECT / "docs").rglob("*.md"))]
LAYERS = ("config", "core", "platform", "domain", "insights", "interfaces")
# Named, but not there, because the build makes it.
MISSING = {"frontend/dist"}


def text_of(document: Path) -> str:
    """Without blocks of code, which contain examples."""
    return re.sub(r"^```.*?^```", "", document.read_text("utf-8"), flags=re.DOTALL | re.MULTILINE)


def headings(document: Path) -> set[str]:
    """The names of the sections in an address, as GitHub writes them."""
    titles = re.findall(r"^#+ (.+)$", text_of(document), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in titles}


def broken_links(document: Path) -> Iterator[str]:
    text = text_of(document)
    for target in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'<img src="([^"]+)"', text):
        if "://" in target:
            continue
        path, _, section = target.partition("#")
        found = (document.parent / path).resolve() if path else document
        if not found.exists() or (section and section not in headings(found)):
            yield target


def broken_paths(document: Path) -> Iterator[str]:
    """Paths begin at a layer of the backend, at `src/` or at the folder of the project."""
    for name in re.findall(r"`([\w.][\w.*/-]*/[\w.*/-]*)`", text_of(document)):
        first = name.split("/")[0]
        if first in LAYERS:
            folder = PROJECT / "backend" / "partstudio"
        elif first == "src":
            folder = PROJECT / "frontend"
        elif (PROJECT / first).is_dir():
            folder = PROJECT
        else:
            continue  # an address such as /healthz, or a type of content
        if name not in MISSING and not any(folder.glob(name.rstrip("/"))):
            yield name


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: path.stem)
def test_links_and_paths(document: Path) -> None:
    assert list(broken_links(document)) == []
    assert list(broken_paths(document)) == []
