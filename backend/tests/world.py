"""Short ways to make approved parts, MPNs and boards for tests that are about something else."""

import io
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any
from uuid import UUID

from partstudio.domain.cad.models import CadRevision, LibraryItem
from partstudio.domain.cad.revisions import new_version, upload_for_part
from partstudio.domain.cad.uploads import File
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus
from partstudio.domain.manufacturers.mpns import MpnDetails, create_mpn, set_status
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    Organisation,
    Parameter,
    Part,
    PartRevision,
)
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.parts.revisions import PartContent, change_part, create_part
from partstudio.domain.products.models import Pcb, PcbRevision
from partstudio.domain.products.pcbs import (
    PcbDetails,
    RevisionDetails,
    create_pcb,
    start_revision,
    upload_bom,
)
from partstudio.platform.identity.models import User
from partstudio.platform.reviews.models import Reviewable
from partstudio.platform.reviews.steps import approve, submit
from tests import cad_files as kicad


def file(content: str | bytes) -> io.BytesIO:
    return io.BytesIO(content.encode() if isinstance(content, str) else content)


def approve_it[T: Reviewable](author: User, reviewer: User, subject: T) -> T:
    """Send a draft and approve it."""
    subject.refresh_from_db()
    if subject.state == "draft":
        subject = submit(author, subject, subject.version)
    return approve(reviewer, subject, subject.version)


# --- Parts -----------------------------------------------------------------


def main() -> Organisation:
    """The organisation that every installation starts with. Its first part is 1102-001."""
    return Organisation.objects.get(name="Main")


def parameter(actor: User, category: Category, name: str, unit: str = "") -> Parameter:
    return save_parameter(actor, category, name=name, kind="number" if unit else "text", unit=unit)


def new_part(
    author: User, category: Category, description: str, values: Mapping[UUID, str] | None = None
) -> Part:
    return create_part(author, main(), category, PartContent(description, values=values or {}))


def approved_part(
    author: User,
    reviewer: User,
    category: Category,
    description: str,
    values: Mapping[UUID, str] | None = None,
) -> Part:
    part = new_part(author, category, description, values)
    approve_it(author, reviewer, part.shown)
    part.refresh_from_db()
    return part


def change(author: User, part: Part, reason: str = "Better", **content: Any) -> PartRevision:
    """Save the edit page with this content."""
    part.refresh_from_db()
    shown = part.revisions.filter(state="draft").first() or part.shown
    content = {"description": shown.description, "notes": shown.notes, **content}
    return change_part(author, part, shown.pk, shown.version, PartContent(**content), reason=reason)


# --- MPNs ------------------------------------------------------------------


def new_mpn(
    author: User, mpn: str = "CRCW0603", manufacturer: str = "Vishay", **details: Any
) -> ManufacturerPart:
    return create_mpn(author, MpnDetails(manufacturer, mpn, **details), confirmed=True)


def approved_mpn(
    author: User,
    reviewer: User,
    mpn: str = "CRCW0603",
    manufacturer: str = "Vishay",
    *,
    status: str = "",
    last_buy_date: date | None = None,
    **details: Any,
) -> ManufacturerPart:
    item = new_mpn(author, mpn, manufacturer, **details)
    if status:
        checked = MpnStatus(status)
        item = set_status(
            author, item, status=checked, source="Website", last_buy_date=last_buy_date
        )
    return approve_it(author, reviewer, item)


def use_mpn(
    author: User, reviewer: User, part: Part, item: ManufacturerPart, **fields: Any
) -> MpnUse:
    """The part may use the MPN, both approved."""
    use = propose_mpn(author, part, item, **fields)
    return approve(reviewer, use, use.version)


# --- Boards ----------------------------------------------------------------


def bom_text(pieces: Mapping[str, Any]) -> str:
    return "KPN,Qty\n" + "".join(f"{kpn},{number}\n" for kpn, number in pieces.items())


def new_board(author: User, pcb: Pcb | str, name: str, bom: Mapping[str, Any] | str) -> PcbRevision:
    """A draft with a BOM of part number to pieces, or with the text of a BOM file."""
    if isinstance(pcb, str):
        pcb = create_pcb(author, PcbDetails(pcb))
    revision = start_revision(author, pcb, RevisionDetails(name))
    text = bom if isinstance(bom, str) else bom_text(bom)
    return upload_bom(author, revision, revision.version, "bom.csv", file(text))


def released_board(
    author: User, reviewer: User, pcb: Pcb | str, name: str, bom: Mapping[str, Any] | str
) -> PcbRevision:
    return approve_it(author, reviewer, new_board(author, pcb, name, bom))


# --- CAD data --------------------------------------------------------------


def cad_files(
    symbol: str = "R", footprint: str = "R_0603", pins: Iterable[str] = ("1", "2")
) -> list[File]:
    """A symbol and a footprint that fit, and a 3D model."""
    pins = tuple(pins)
    return [
        File(f"{symbol}.kicad_sym", kicad.library(kicad.symbol(symbol, pins))),
        File(f"{footprint}.kicad_mod", kicad.footprint(footprint, pins)),
        File(f"{footprint}.step", kicad.step()),
    ]


def new_cad(author: User, part: Part, files: Iterable[File] | None = None) -> CadRevision:
    """A draft with the CAD data of a part."""
    return upload_for_part(author, part, None, cad_files() if files is None else files)


def cad_for(
    author: User, reviewer: User, part: Part, files: Iterable[File] | None = None
) -> CadRevision:
    """Approved CAD data for an approved part."""
    return approve_it(author, reviewer, new_cad(author, part, files))


def next_footprint(
    author: User, name: str = "R_0603", pads: Iterable[str] = ("1", "2", "3")
) -> CadRevision:
    """A draft with a new version of a footprint."""
    file = File(f"{name}.kicad_mod", kicad.footprint(name, tuple(pads)))
    return new_version(author, LibraryItem.objects.get(name=name), "Better", [file])
