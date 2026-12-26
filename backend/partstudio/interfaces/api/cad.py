"""The CAD data of parts: symbols, footprints with their 3D models, and changes of them."""

from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from typing import Literal
from uuid import UUID

from django.http import FileResponse, HttpResponse
from ninja import File, Form, Router, UploadedFile
from pydantic import BaseModel

from partstudio.core.errors import Missing
from partstudio.core.models import get
from partstudio.domain.cad import revisions, uploads
from partstudio.domain.cad.checks import check_convention, check_pair
from partstudio.domain.cad.comparison import differences
from partstudio.domain.cad.fitting import newest, pairs_of
from partstudio.domain.cad.kicad import drawing
from partstudio.domain.cad.kicad.geometry import Box
from partstudio.domain.cad.models import (
    Assignment,
    CadRevision,
    ItemKind,
    ItemVersion,
    LibraryItem,
    ModelView,
)
from partstudio.domain.cad.queries import (
    assignment_before,
    contents_of,
    versions_before,
    versions_shown,
)
from partstudio.domain.cad.values import automatic_values
from partstudio.domain.cad.views import draw, drawing_id, views_of
from partstudio.domain.parts.models import Part
from partstudio.domain.parts.revisions import open_revision
from partstudio.interfaces.api.auth import IN_KICAD, Request
from partstudio.interfaces.api.common import PersonRef, person
from partstudio.interfaces.api.files import (
    KEPT,
    content_of,
    name_of,
    send_drawing,
    send_file,
    send_view,
)
from partstudio.interfaces.api.parts import find_part
from partstudio.interfaces.api.reviews import Move, move
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import last_move, pending
from partstudio.platform.reviews.models import State, Step

router = Router(tags=["CAD data"])


# --- One symbol or footprint -----------------------------------------------


class Pin(BaseModel):
    number: str
    name: str
    type: str
    unit: int  # 0: of all units


class SymbolInfo(BaseModel):
    reference: str
    units: int
    pins: list[Pin]


class ViewState(StrEnum):
    READY = "ready"
    WAITING = "waiting"  # the worker is making it
    MISSING = "missing"  # there is none, and `problem` says why


class ModelInfo(BaseModel):
    """The 3D model of a footprint."""

    name: str
    state: ViewState
    problem: str
    view: str  # another view has another ID, so browsers can keep each of them
    size: list[float] | None  # in mm


class FootprintInfo(BaseModel):
    pads: int
    smd: int
    through_hole: int
    holes: int  # without copper
    pitch: float | None  # in mm, like all sizes
    size: list[float] | None  # of the courtyard
    model: ModelInfo | None


class ItemVersionInfo(BaseModel):
    """A symbol or footprint in one of its versions."""

    id: UUID
    item: UUID
    kind: ItemKind
    name: str
    number: int
    approved: bool
    description: str
    drawing: str  # another drawing has another ID, so browsers can keep each of them
    symbol: SymbolInfo | None
    footprint: FootprintInfo | None


def _symbol(version: ItemVersion) -> SymbolInfo:
    facts = version.facts
    pins = [
        Pin(number=pin["number"], name=pin["name"], type=pin["type"], unit=pin["unit"])
        for pin in facts["pins"]
    ]
    return SymbolInfo(reference=facts["reference"], units=facts["units"], pins=pins)


def _footprint(version: ItemVersion, view: ModelView | None) -> FootprintInfo:
    facts = version.facts
    return FootprintInfo(
        pads=len(facts["pads"]),
        smd=facts["smd"],
        through_hole=facts["through_hole"],
        holes=facts["holes"],
        pitch=facts["pitch"],
        size=facts["size"],
        model=_model(facts["models"][0], view) if facts["models"] else None,
    )


def _model(model: Mapping[str, object], view: ModelView | None) -> ModelInfo:
    state, problem = ViewState.WAITING, ""
    if not model["inside"]:
        state = ViewState.MISSING
        problem = "This 3D model comes with KiCad. Upload it too to see it here."
        if not model["with_kicad"]:
            problem = "KiCad draws this simple body itself."
    elif view and view.file_id:
        state = ViewState.READY
    elif view and view.problem:
        state, problem = ViewState.MISSING, view.problem
    return ModelInfo(
        name=str(model["name"]),
        state=state,
        problem=problem,
        view=(view.file_id or "")[:16] if view else "",
        size=view.size if view else None,
    )


def version_infos(versions: Iterable[ItemVersion]) -> dict[UUID, ItemVersionInfo]:
    """By the ID of the version."""
    versions = list(versions)
    views = views_of(versions)
    return {
        version.pk: ItemVersionInfo(
            id=version.pk,
            item=version.item_id,
            kind=ItemKind(version.item.kind),
            name=version.item.name,
            number=version.number,
            approved=version.revision.is_approved,
            description=version.facts["description"],
            drawing=drawing_id(version),
            symbol=_symbol(version) if version.item.kind == ItemKind.SYMBOL else None,
            footprint=_footprint(version, views.get(version.file_id))
            if version.item.kind == ItemKind.FOOTPRINT
            else None,
        )
        for version in versions
    }


# --- Pictures and files ----------------------------------------------------


def _version(pk: UUID) -> ItemVersion:
    return get(ItemVersion.objects.select_related("item", "file", "revision__part"), pk=pk)


@router.get("/cad-versions/{uuid:version_id}/drawing", response={200: None}, auth=IN_KICAD)
def get_cad_drawing(request: Request, version_id: UUID) -> HttpResponse:
    """As SVG. Add the ID of the drawing as `v`, so that another drawing has another address."""
    require(request.user, Privilege.PART_VIEW)
    return send_drawing(draw(_version(version_id)).svg)


class Area(BaseModel):
    """In the units of the drawing."""

    x: float
    y: float
    width: float
    height: float


class DrawnLine(BaseModel):
    path: str  # as in the attribute `d` of an SVG path
    width: float  # 0: it is an area


class DrawnText(BaseModel):
    text: str
    x: float
    y: float
    size: float
    angle: float
    anchor: Literal["start", "middle", "end"]


class Place(BaseModel):
    """One of the places where a pin or a pad is, and how it is drawn there."""

    area: Area
    x: float  # by this much the lines and texts have to be moved
    y: float
    lines: list[DrawnLine]
    texts: list[DrawnText]


class Spot(BaseModel):
    """A pin or a pad in a drawing, so that a page can mark it."""

    numbers: list[str]  # one pin can stand for several pads
    places: list[Place]


class Spots(BaseModel):
    view: Area  # what the drawing shows
    spots: list[Spot]


def _area(box: Box) -> Area:
    return Area(
        x=round(box.left, 4),
        y=round(box.top, 4),
        width=round(box.width, 4),
        height=round(box.height, 4),
    )


def _place(place: drawing.Place) -> Place:
    return Place(
        area=_area(place.box),
        x=round(place.shift[0], 4),
        y=round(place.shift[1], 4),
        lines=[
            DrawnLine(path=piece.path, width=piece.width)
            for piece in place.pieces
            if isinstance(piece, drawing.Line)
        ],
        texts=[
            DrawnText(
                text=piece.text,
                x=round(piece.at[0], 4),
                y=round(piece.at[1], 4),
                size=round(piece.size, 4),
                angle=piece.angle,
                anchor=piece.anchor,
            )
            for piece in place.pieces
            if isinstance(piece, drawing.Text)
        ],
    )


@router.get("/cad-versions/{uuid:version_id}/spots", response=Spots, auth=IN_KICAD)
def get_cad_spots(request: Request, response: HttpResponse, version_id: UUID, v: str = "") -> Spots:
    """Where and how the pins or pads are drawn in the drawing with the ID `v`."""
    require(request.user, Privilege.PART_VIEW)
    drawn = draw(_version(version_id))
    if v:
        response["Cache-Control"] = KEPT
    return Spots(
        view=_area(drawn.view),
        spots=[
            Spot(numbers=list(numbers), places=[_place(place) for place in places])
            for numbers, places in drawn.spots.items()
        ],
    )


class KlcFinding(BaseModel):
    """What the KiCad Library Convention says about a symbol or footprint."""

    rule: str
    link: str  # to its text
    text: str
    must: bool  # otherwise it is only recommended
    numbers: list[str]  # of the pins or pads that it is about


@router.get("/cad-versions/{uuid:version_id}/klc", response=list[KlcFinding])
def get_cad_klc(request: Request, version_id: UUID) -> list[KlcFinding]:
    """Without the rules that the company does not follow. Whoever approves it decides."""
    require(request.user, Privilege.PART_VIEW)
    return [
        KlcFinding(
            rule=finding.rule,
            link=finding.link,
            text=finding.text,
            must=finding.must,
            numbers=list(finding.numbers),
        )
        for finding in check_convention(_version(version_id))
    ]


@router.get("/cad-versions/{uuid:version_id}/view", response={200: None})
def get_cad_view(request: Request, version_id: UUID) -> FileResponse:
    """The 3D view of a footprint as GLB. Add its ID as `v`."""
    require(request.user, Privilege.PART_VIEW)
    version = _version(version_id)
    view = views_of([version]).get(version.file_id)
    if view is None or view.file is None:
        raise Missing("There is no 3D view.")
    return send_view(view.file)


@router.get("/cad-versions/{uuid:version_id}/file", response={200: None})
def get_cad_file(request: Request, version_id: UUID) -> FileResponse:
    """For KiCad. A footprint has its 3D model in it."""
    require(request.user, Privilege.CAD_DOWNLOAD)
    version = _version(version_id)
    kind = uploads.SYMBOLS if version.item.kind == ItemKind.SYMBOL else uploads.FOOTPRINTS
    return send_file(version.file, f"{version.item.name}{kind}")


# --- What a part has -------------------------------------------------------


class CadContent(BaseModel):
    symbol: ItemVersionInfo | None
    footprint: ItemVersionInfo | None
    pads: dict[str, list[str]]  # of the pins whose pads have other numbers
    value: str  # empty: the automatic one
    errors: list[str]  # why it cannot be sent
    notes: list[str]  # what a reviewer should know


def _content(assignment: Assignment, versions: Mapping[UUID, ItemVersion]) -> CadContent:
    symbol = versions.get(assignment.symbol_id) if assignment.symbol_id else None
    footprint = versions.get(assignment.footprint_id) if assignment.footprint_id else None
    infos = version_infos(version for version in (symbol, footprint) if version)
    name = footprint.item.name if footprint else ""
    findings = check_pair(
        symbol.facts if symbol else None, footprint.facts if footprint else None, name
    )
    return CadContent(
        symbol=infos[symbol.pk] if symbol else None,
        footprint=infos[footprint.pk] if footprint else None,
        pads=symbol.facts["pads"].get(name, {}) if symbol else {},
        value=assignment.value,
        errors=list(findings.errors),
        notes=list(findings.notes),
    )


def _items(assignment: Assignment | None) -> list[UUID]:
    if assignment is None:
        return []
    return [pk for pk in (assignment.symbol_id, assignment.footprint_id) if pk]


class OpenCad(CadContent):
    """A change that is not approved yet."""

    id: UUID
    state: State
    version: int
    change_reason: str
    needs_reason: bool
    with_part: bool  # it is sent and approved together with the part
    pending: list[PersonRef]  # who was asked and has not answered
    move: Move | None


class PartCad(BaseModel):
    approved: CadContent | None
    open: OpenCad | None
    automatic_value: str
    can_edit: bool
    can_download: bool


def _open(revision: CadRevision, *, has_approved: bool) -> OpenCad:
    assignment = revision.assignments.get()
    versions = versions_shown(revision, _items(assignment))
    moved = last_move(revision)
    replaced = versions_before(revision)
    return OpenCad(
        **dict(_content(assignment, versions)),
        id=revision.pk,
        state=State(revision.state),
        version=revision.version,
        change_reason=revision.change_reason,
        needs_reason=has_approved or bool(replaced),
        with_part=revision.part is not None and revision.part.current_id is None,
        pending=[person(one) for one in pending(revision)],
        move=move(moved) if moved and moved.step == Step.RETURNED else None,
    )


def _part_cad(user: User, part: Part) -> PartCad:
    known, opened = revisions.approved_cad(part), revisions.open_cad(part)
    first = None if part.current_id else open_revision(part)
    locked = [one for one in (opened, first) if one and one.state == State.IN_REVIEW]
    return PartCad(
        approved=_content(known, newest(_items(known))) if known else None,
        open=_open(opened, has_approved=known is not None) if opened else None,
        automatic_value=automatic_values([part])[part.pk],
        can_edit=user.may(Privilege.CAD_EDIT)
        and not locked
        and (part.current_id is not None or first is not None),
        can_download=user.may(Privilege.CAD_DOWNLOAD),
    )


@router.get("/parts/{number:kpn}/cad", response=PartCad)
def get_part_cad(request: Request, kpn: str) -> PartCad:
    require(request.user, Privilege.PART_VIEW)
    return _part_cad(request.user, find_part(kpn))


class CadUpload(BaseModel):
    version: int | None = None  # of the draft that the person has seen, if there is one
    symbol: str = ""  # which one, if the file has several
    same_name: revisions.SameName = revisions.SameName.ASK


def cad_files(given: Sequence[UploadedFile]) -> list[uploads.File]:
    return uploads.load((name_of(one), content_of(one)) for one in given)


@router.post("/parts/{number:kpn}/cad/files", response=PartCad)
def upload_part_cad(
    request: Request, kpn: str, data: Form[CadUpload], files: File[list[UploadedFile]]
) -> PartCad:
    """Take a symbol, a footprint and 3D models, together or one after the other."""
    part = find_part(kpn)
    revisions.upload_for_part(
        request.user,
        part,
        data.version,
        cad_files(files),
        symbol=data.symbol,
        same_name=data.same_name,
    )
    return _part_cad(request.user, part)


class CadChoice(BaseModel):
    version: int | None = None
    symbol: UUID | None
    footprint: UUID | None
    value: str = ""
    change_reason: str = ""


def _item(pk: UUID | None) -> LibraryItem | None:
    return get(LibraryItem, pk=pk) if pk else None


@router.put("/parts/{number:kpn}/cad", response=PartCad)
def choose_part_cad(request: Request, kpn: str, data: CadChoice) -> PartCad:
    """Choose a symbol and a footprint of the library, and the value."""
    part = find_part(kpn)
    choice = revisions.Choice(
        _item(data.symbol), _item(data.footprint), data.value, data.change_reason
    )
    revisions.choose_for_part(request.user, part, data.version, choice)
    return _part_cad(request.user, part)


# --- Changes ---------------------------------------------------------------


class ChangedItem(BaseModel):
    now: ItemVersionInfo
    before: ItemVersionInfo | None  # nothing: it is new in the library
    differences: list[str]
    parts: int  # that use it already


class ItemPair(BaseModel):
    """A symbol and a footprint that some part uses together."""

    name: str
    parts: int
    errors: list[str]
    notes: list[str]


class PartName(BaseModel):
    kpn: str
    description: str


class CadChange(BaseModel):
    id: UUID
    name: str
    state: State
    version: int
    change_reason: str
    needs_reason: bool
    part: PartName | None  # nothing: it only changes the library
    content: CadContent | None  # what the part gets
    before: CadContent | None  # what it had
    automatic_value: str
    items: list[ChangedItem]  # what is new in the library
    pairs: list[ItemPair]  # of an open change; it also concerns parts that it does not name
    can_edit: bool


def part_name(part: Part) -> PartName:
    return PartName(kpn=part.kpn, description=part.shown.description)


def cad_change(user: User, pk: UUID) -> CadChange:
    change = get(CadRevision.objects.select_related("part__shown"), pk=pk)
    part, assignment, earlier = change.part, change.assignments.first(), None
    if part:
        earlier = assignment_before(change)
    shown = versions_shown(change, {*_items(assignment), *_items(earlier)})
    replaced, new = versions_before(change), list(contents_of(change))
    used = revisions.count_parts([version.item for version in new])
    infos = version_infos([*new, *replaced.values()])
    return CadChange(
        id=change.pk,
        name=str(change),
        state=State(change.state),
        version=change.version,
        change_reason=change.change_reason,
        needs_reason=not part or earlier is not None or bool(replaced),
        part=part_name(part) if part else None,
        content=_content(assignment, shown) if assignment else None,
        before=_content(earlier, shown | replaced) if earlier else None,
        automatic_value=automatic_values([part])[part.pk] if part else "",
        items=[
            ChangedItem(
                now=infos[version.pk],
                before=infos[replaced[version.item_id].pk] if version.item_id in replaced else None,
                differences=differences(replaced[version.item_id].facts, version.facts)
                if version.item_id in replaced
                else [],
                parts=used[version.item_id],
            )
            for version in new
        ],
        pairs=[
            ItemPair(
                name=str(pair),
                parts=pair.parts,
                errors=list(pair.findings.errors),
                notes=list(pair.findings.notes),
            )
            for pair in (pairs_of(change) if change.is_open else ())
        ],
        can_edit=change.state == State.DRAFT and user.may(Privilege.CAD_EDIT),
    )


@router.get("/cad-changes/{uuid:change_id}", response=CadChange)
def get_cad_change(request: Request, change_id: UUID) -> CadChange:
    require(request.user, Privilege.PART_VIEW)
    return cad_change(request.user, change_id)


class NewCadChange(BaseModel):
    change_reason: str
    same_name: revisions.SameName = revisions.SameName.ASK


@router.post("/cad-changes", response={201: CadChange})
def create_cad_change(
    request: Request, data: Form[NewCadChange], files: File[list[UploadedFile]]
) -> CadChange:
    """Bring many symbols and footprints into the library, or new versions of them."""
    change = revisions.change_library(
        request.user, data.change_reason, cad_files(files), same_name=data.same_name
    )
    return cad_change(request.user, change.pk)


class MoreCadFiles(BaseModel):
    version: int
    same_name: revisions.SameName = revisions.SameName.ASK


@router.post("/cad-changes/{uuid:change_id}/files", response=CadChange)
def add_cad_files(
    request: Request,
    change_id: UUID,
    data: Form[MoreCadFiles],
    files: File[list[UploadedFile]],
) -> CadChange:
    revisions.upload_to_change(
        request.user,
        get(CadRevision, pk=change_id),
        data.version,
        cad_files(files),
        same_name=data.same_name,
    )
    return cad_change(request.user, change_id)


class CadChangeReason(BaseModel):
    version: int
    change_reason: str


@router.put("/cad-changes/{uuid:change_id}", response=CadChange)
def rename_cad_change(request: Request, change_id: UUID, data: CadChangeReason) -> CadChange:
    change = get(CadRevision, pk=change_id)
    revisions.rename_change(request.user, change, data.version, data.change_reason)
    return cad_change(request.user, change_id)


@router.delete("/cad-versions/{uuid:version_id}", response={204: None})
def remove_cad_version(request: Request, version_id: UUID) -> HttpResponse:
    """Take a symbol or footprint out of a draft."""
    revisions.remove_from_change(request.user, _version(version_id))
    return HttpResponse(status=204)
