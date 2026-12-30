"""What the page in KiCad's panel “Remote Symbols” shows and places in the schematic.

These are the approved parts that KiCad's HTTP library has too, and what is in review, for the
people who take part in it. The page itself is in `frontend/src/panel`, and the sign-in in
`interfaces/eda/kicad/panel.py`.
"""

import base64
import json
from collections.abc import Iterable, Mapping, Sequence
from uuid import UUID

from django.conf import settings
from ninja import Query, Router
from pydantic import BaseModel

from partstudio.core.errors import Conflict, Missing
from partstudio.core.models import get
from partstudio.domain.cad.catalogue import Entry, entries, find_offered
from partstudio.domain.cad.components import Component, component_of, is_installed
from partstudio.domain.cad.models import CadRevision
from partstudio.domain.cad.trials import Trial, entry_of, trials
from partstudio.domain.parts.avl import listed_uses
from partstudio.domain.parts.models import MpnUse, Part, PartRevision
from partstudio.interfaces import links
from partstudio.interfaces.api.auth import IN_KICAD, Request
from partstudio.interfaces.api.cad import ItemVersionInfo, version_infos
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import Item, inbox
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.workflow import workflow_named

router = Router(tags=["KiCad's panel"], auth=IN_KICAD)


class ComponentRow(BaseModel):
    kpn: str
    value: str
    description: str


class ComponentQuery(PageQuery):
    q: str = ""  # number, description or MPN
    category: str = ""  # its code


def _rows(parts: Sequence[Part]) -> list[ComponentRow]:
    return [
        ComponentRow(kpn=entry.part.kpn, value=entry.value, description=entry.description)
        for entry in entries(parts)
    ]


@router.get("/kicad/components", response=Page[ComponentRow])
def list_components(request: Request, query: Query[ComponentQuery]) -> Page[ComponentRow]:
    """Approved parts with approved CAD data, without those that are marked “do not use”."""
    require(request.user, Privilege.PART_VIEW)
    return page_of_rows(find_offered(query.q, query.category), query, _rows)


class NamedValue(BaseModel):
    name: str
    value: str


class ComponentMpn(BaseModel):
    manufacturer: str
    mpn: str
    approved: bool  # for this part


class ComponentDetail(BaseModel):
    kpn: str
    category: str  # its name
    value: str
    description: str
    symbol: ItemVersionInfo
    footprint: ItemVersionInfo | None
    pads: dict[str, list[str]]  # of the pins whose pads have other numbers
    footprint_installed: bool  # otherwise it is copied into the project
    values: list[NamedValue]
    mpns: list[ComponentMpn]


def _entry(kpn: str) -> Entry:
    found = entries(find_offered().filter(kpn=kpn))
    if not found:
        raise Missing(f"{kpn} is not in the library any more.")
    return found[0]


@router.get("/kicad/components/{number:kpn}", response=ComponentDetail)
def get_component(request: Request, kpn: str) -> ComponentDetail:
    require(request.user, Privilege.PART_VIEW)
    entry = _entry(kpn)
    return _detail(entry, listed_uses(entry.part).filter(state=State.APPROVED), request.user)


def _detail(entry: Entry, uses: Iterable[MpnUse], person: User) -> ComponentDetail:
    symbol, footprint = entry.symbol, entry.footprint
    infos = version_infos(version for version in (symbol, footprint) if version)
    return ComponentDetail(
        kpn=entry.part.kpn,
        category=entry.part.category.name,
        value=entry.value,
        description=entry.description,
        symbol=infos[symbol.pk],
        footprint=infos[footprint.pk] if footprint else None,
        pads=symbol.facts["pads"].get(footprint.item.name, {}) if footprint else {},
        footprint_installed=footprint is not None and is_installed(footprint, person),
        values=[NamedValue(name=name, value=value) for name, value in entry.parameters],
        mpns=[
            ComponentMpn(
                manufacturer=use.manufacturer_part.manufacturer.name,
                mpn=use.manufacturer_part.mpn,
                approved=use.state == State.APPROVED,
            )
            for use in uses
        ],
    )


class ComponentFiles(BaseModel):
    """What KiCad needs to place it. The page hands both over as they are."""

    library: str  # in the project, behind a prefix of KiCad
    data: str


@router.get("/kicad/components/{number:kpn}/files", response=ComponentFiles)
def get_component_files(request: Request, kpn: str) -> ComponentFiles:
    _require_files(request.user)
    link = settings.BASE_URL + links.part(kpn)
    component = component_of(_entry(kpn), link, request.user)
    return ComponentFiles(library="partstudio", data=_as_kicad_reads(component))


def _require_files(person: User) -> None:
    for privilege in (Privilege.PART_VIEW, Privilege.CAD_DOWNLOAD):
        require(person, privilege)


def _as_kicad_reads(component: Component) -> str:
    """A list of files in the format of the command PLACE_COMPONENT."""
    pieces = {"symbol": component.symbol, "footprint": component.footprint}
    files = [
        {
            "type": kind,
            "name": piece.name,
            "content": base64.b64encode(piece.content).decode(),
            "compression": "NONE",
        }
        for kind, piece in pieces.items()
        if piece
    ]
    return base64.b64encode(json.dumps(files).encode()).decode()


# --- In review -------------------------------------------------------------


class TrialRow(BaseModel):
    """A part that shows what is reviewed. A change of the library can have several."""

    kind: str
    id: UUID  # of the review
    kpn: str
    description: str
    what: str  # is reviewed, in a few words
    state: State
    returned: bool


class Trials(BaseModel):
    """The same lists as those of all reviews, with what a schematic can have."""

    waiting: list[TrialRow]  # this person should decide or comment
    others: list[TrialRow]  # they could decide, but someone else was asked
    own: list[TrialRow]  # their open work


@router.get("/kicad/reviews", response=Trials)
def list_trials(request: Request) -> Trials:
    require(request.user, Privilege.PART_VIEW)
    # What waits depends on the right to approve, which the panel never has. It is only read here
    # to choose the rows.
    person = User.objects.get(pk=request.user.pk)
    lists = inbox(person, (PartRevision.AUDIT_TYPE, CadRevision.AUDIT_TYPE))
    found = trials(item.subject for item in (*lists.waiting, *lists.others, *lists.own))
    return Trials(
        waiting=_trial_rows(lists.waiting, found),
        others=_trial_rows(lists.others, found),
        own=_trial_rows(lists.own, found),
    )


def _trial_rows(items: Iterable[Item], found: Mapping[UUID, list[Trial]]) -> list[TrialRow]:
    return [
        TrialRow(
            kind=item.workflow.kind,
            id=item.subject.pk,
            kpn=trial.part.kpn,
            description=trial.revision.description,
            what=_what_is_new(trial),
            state=State(item.subject.state),
            returned=item.returned,
        )
        for item in items
        for trial in found.get(item.subject.pk, [])
    ]


def _what_is_new(trial: Trial) -> str:
    match trial.subject:
        case PartRevision(number=number):
            return f"Revision {number}" if trial.part.current_id else "New part"
        case CadRevision(part=None, change_reason=reason):
            return reason
    return "CAD data"


def _trial(person: User, kind: str, pk: UUID, kpn: str) -> Trial:
    flow = workflow_named(kind)
    require(person, flow.view)
    subject = get(flow.shown(), pk=pk)
    if not subject.is_open:
        raise Conflict("This is already decided.")
    for trial in trials([subject]).get(pk, []):
        if trial.part.kpn == kpn:
            return trial
    raise Missing(f"This review has no symbol for {kpn}.")


class TrialDetail(ComponentDetail):
    reason: str  # for the change


@router.get("/kicad/reviews/{kind}/{uuid:subject_id}/{number:kpn}", response=TrialDetail)
def get_trial(request: Request, kind: str, subject_id: UUID, kpn: str) -> TrialDetail:
    """The part as it would be. Its MPNs are the approved and the proposed ones."""
    trial = _trial(request.user, kind, subject_id, kpn)
    detail = _detail(entry_of(trial), listed_uses(trial.part), request.user)
    return TrialDetail(**dict(detail), reason=trial.subject.change_reason)


@router.get("/kicad/reviews/{kind}/{uuid:subject_id}/{number:kpn}/files", response=ComponentFiles)
def get_trial_files(request: Request, kind: str, subject_id: UUID, kpn: str) -> ComponentFiles:
    """Goes to a library of its own in the project, so that it never replaces an approved part."""
    _require_files(request.user)
    entry = entry_of(_trial(request.user, kind, subject_id, kpn))
    link = settings.BASE_URL + links.review(kind, subject_id)
    component = component_of(entry, link, request.user, approved=False)
    return ComponentFiles(library="partstudio_review", data=_as_kicad_reads(component))
