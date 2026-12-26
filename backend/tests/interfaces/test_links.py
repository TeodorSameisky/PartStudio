"""The backend links to pages that the app defines. Both have to mean the same addresses."""

import re
from collections.abc import Iterator
from inspect import isfunction, signature
from uuid import uuid4

from django.conf import settings

from partstudio.interfaces import links
from partstudio.platform.reviews.workflow import workflows

# The same pairs stand in the test of frontend/src/app/part-number.ts. They must never change:
# people store these addresses in EDA libraries.
PART_ADDRESSES = {
    "1102-001": "/parts/1102-001",
    "R0603-10K-1": "/parts/R0603-10K-1",
    "C_4.7u": "/parts/C_4.7u",
    "C0805-1U/25": "/parts/C0805-1U~2F25",
    "10k 1%": "/parts/10k~201~25",
    "A+B#3?x=1&y": "/parts/A~2BB~233~3Fx~3D1~26y",
    "(old) 'x'!*~": "/parts/~28old~29~20~27x~27~21~2A~7E",
    "Größe Ω": "/parts/Gr~C3~B6~C3~9Fe~20~CE~A9",
}

APP = settings.PROJECT_DIR / "frontend" / "src"


def pages_of_the_app() -> list[str]:
    """The addresses in the code of the app, such as /parts/$kpn."""
    made = re.findall(
        r'const (\w+) = createRoute\(\{\s*getParentRoute: \(\) => (\w+),\s*path: "([^"]+)"',
        (APP / "app" / "routes.tsx").read_text(encoding="utf-8"),
    )
    paths = {"root": ""}
    for name, parent, path in made:
        paths[name] = paths[parent] + path
    return [path for path in paths.values() if path]


def links_of_the_backend() -> Iterator[str]:
    yield links.REVIEWS
    yield links.LIBRARY
    yield links.AI_CLIENTS
    for place in links._PLACES.values():
        yield place.page(uuid4())
    for name, function in vars(links).items():
        others = ("of_subject", "in_address", "from_address")
        if isfunction(function) and function.__module__ == links.__name__ and name not in others:
            details = signature(function)
            if details.return_annotation is str:
                yield function(*(uuid4() for _ in details.parameters))


def test_the_address_of_a_part_never_changes() -> None:
    for kpn, address in PART_ADDRESSES.items():
        assert links.part(kpn) == address
        assert links.from_address(address.removeprefix("/parts/")) == kpn
    for typed in ("10k 1%", "R~x", "A~", "Ω"):  # written into the address as it is
        assert links.from_address(typed) == typed


def test_every_link_leads_to_a_page() -> None:
    pages = [
        re.compile("/".join("[^/]+" if part.startswith("$") else part for part in page.split("/")))
        for page in pages_of_the_app()
    ]
    assert len(pages) > 50
    found = list(links_of_the_backend())
    assert len(found) > 25
    assert [link for link in found if not any(page.fullmatch(link) for page in pages)] == []


def test_every_kind_of_review_can_be_shown() -> None:
    """docs/architecture/approval.md lists what a new kind needs besides its workflow."""
    page = (APP / "features" / "reviews" / "ReviewPage.tsx").read_text(encoding="utf-8")
    words = (APP / "labels.ts").read_text(encoding="utf-8")
    kinds = {flow.kind for flow in workflows()}
    assert len(kinds) >= 4
    assert kinds <= links._PLACES.keys()
    assert kinds <= set(re.findall(r"^  (\w+): \{ Content:", page, re.MULTILINE))
    assert kinds <= set(re.findall(r'^  (\w+): "', words, re.MULTILINE))
