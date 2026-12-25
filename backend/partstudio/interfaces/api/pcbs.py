"""PCBs, their revisions, BOMs and manufacturing files."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from django.http import FileResponse, HttpResponse
from ninja import File, Form, Query, Router, UploadedFile
from pydantic import BaseModel

from partstudio.core.errors import Missing
from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.products import pcbs, pictures
from partstudio.domain.products.bom import KnownLine, LineProblem, count_problems, known_lines
from partstudio.domain.products.comparison import LineChange, PcbComparison, compare_pcb
from partstudio.domain.products.models import (
    BomDownload,
    Pcb,
    PcbFile,
    PcbFileKind,
    PcbRevision,
)
from partstudio.domain.products.queries import events_of_pcb, find_pcbs
from partstudio.interfaces.api.audit import AuditEntry, history
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import (
    MpnInfo,
    PcbRevisionRef,
    PersonRef,
    ProductRef,
    mpn_info,
    person,
    person_or_none,
    product_ref,
    revision_ref,
)
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.files import content_of, name_of, send_file, send_picture
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.interfaces.api.reviews import Move, move
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.inbox import last_move, pending
from partstudio.platform.reviews.models import State, Step

router = Router(tags=["PCBs"])


# --- PCBs ------------------------------------------------------------------


class PcbRow(BaseModel):
    id: UUID
    name: str
    description: str
    picture: UUID | None
    released: PcbRevisionRef | None  # the newest one
    drafts: list[PcbRevisionRef]  # not released yet
    products: list[ProductRef]


class PcbQuery(PageQuery):
    q: str = ""


def _rows(page: Sequence[Pcb]) -> list[PcbRow]:
    rows = []
    for pcb in page:
        revisions = pcb.revisions.all()
        released = pcb.current if pcb.current and pcb.current.is_approved else None
        rows.append(
            PcbRow(
                id=pcb.pk,
                name=pcb.name,
                description=pcb.description,
                picture=pcb.picture_id,
                released=revision_ref(released) if released else None,
                drafts=[revision_ref(one) for one in revisions if one.is_open],
                products=[product_ref(use.product) for use in pcb.uses.all()],
            )
        )
    return rows


@router.get("/pcbs", response=Page[PcbRow])
def list_pcbs(request: Request, query: Query[PcbQuery]) -> Page[PcbRow]:
    require(request.user, Privilege.PRODUCT_VIEW)
    found = find_pcbs(query=query.q.strip()).prefetch_related("revisions", "uses__product")
    return page_of_rows(found, query, _rows)


class PcbRevisionRow(PcbRevisionRef):
    replaced: bool  # there is a newer release
    notes: str
    repository_ref: str
    created_at: datetime
    created_by: PersonRef
    decided_at: datetime | None
    decided_by: PersonRef | None


class PcbUse(ProductRef):
    quantity: int


class PcbDetail(BaseModel):
    id: UUID
    name: str
    description: str
    repository_url: str
    picture: UUID | None
    version: int
    revisions: list[PcbRevisionRow]
    products: list[PcbUse]
    can_edit: bool


def _uses(pcb: Pcb) -> list[PcbUse]:
    uses = pcb.uses.select_related("product").order_by("product__name")
    return [PcbUse(**dict(product_ref(use.product)), quantity=use.quantity) for use in uses]


def _detail(user: User, pk: UUID) -> PcbDetail:
    pcb = get(Pcb, pk=pk)
    revisions = pcb.revisions.filter(state__in=pcbs.KEPT)
    return PcbDetail(
        id=pcb.pk,
        name=pcb.name,
        description=pcb.description,
        repository_url=pcb.repository_url,
        picture=pcb.picture_id,
        version=pcb.version,
        revisions=[
            PcbRevisionRow(
                **dict(revision_ref(one)),
                replaced=one.is_approved and one.pk != pcb.current_id,
                notes=one.notes,
                repository_ref=one.repository_ref,
                created_at=one.created_at,
                created_by=person(one.created_by),
                decided_at=one.decided_at,
                decided_by=person_or_none(one.decided_by),
            )
            for one in revisions.select_related("created_by", "decided_by")
        ],
        products=_uses(pcb),
        can_edit=user.may(Privilege.PRODUCT_EDIT),
    )


@router.get("/pcbs/{uuid:pcb_id}", response=PcbDetail)
def get_pcb(request: Request, pcb_id: UUID) -> PcbDetail:
    require(request.user, Privilege.PRODUCT_VIEW)
    return _detail(request.user, pcb_id)


class PcbData(BaseModel):
    name: str
    description: str = ""
    repository_url: str = ""


class PcbChange(PcbData):
    version: int
    reason: str = ""


def _details(data: PcbData) -> pcbs.PcbDetails:
    return pcbs.PcbDetails(data.name, data.description, data.repository_url)


@router.post("/pcbs", response={201: PcbDetail})
def create_pcb(request: Request, data: PcbData) -> PcbDetail:
    return _detail(request.user, pcbs.create_pcb(request.user, _details(data)).pk)


@router.put("/pcbs/{uuid:pcb_id}", response=PcbDetail)
def update_pcb(request: Request, pcb_id: UUID, data: PcbChange) -> PcbDetail:
    pcb = get(Pcb, pk=pcb_id)
    pcbs.update_pcb(request.user, pcb, data.version, _details(data), reason=data.reason)
    return _detail(request.user, pcb_id)


@router.get("/pcbs/{uuid:pcb_id}/history", response=Page[AuditEntry])
def get_pcb_history(request: Request, pcb_id: UUID, query: Query[PageQuery]) -> Page[AuditEntry]:
    require(request.user, Privilege.PRODUCT_VIEW)
    return history(request.user, events_of_pcb(get(Pcb, pk=pcb_id)), query)


@router.get("/pcbs/{uuid:pcb_id}/picture", response={200: None})
def get_pcb_picture(request: Request, pcb_id: UUID, small: bool = False) -> HttpResponse:
    """Add its ID as `v`, so that a new picture has another address."""
    require(request.user, Privilege.PRODUCT_VIEW)
    pcb = get(Pcb.objects.select_related("picture"), pk=pcb_id)
    return send_picture(pcb.picture, small=small)


@router.post("/pcbs/{uuid:pcb_id}/picture", response=PcbDetail)
def set_pcb_picture(request: Request, pcb_id: UUID, picture: File[UploadedFile]) -> PcbDetail:
    pictures.set_picture(request.user, get(Pcb, pk=pcb_id), content_of(picture))
    return _detail(request.user, pcb_id)


@router.delete("/pcbs/{uuid:pcb_id}/picture", response={204: None})
def remove_pcb_picture(request: Request, pcb_id: UUID) -> HttpResponse:
    pictures.remove_picture(request.user, get(Pcb, pk=pcb_id))
    return HttpResponse(status=204)


# --- Revisions -------------------------------------------------------------


class PcbFileInfo(BaseModel):
    id: UUID
    kind: PcbFileKind
    name: str
    size: int
    checksum: str


class PcbRevisionDetail(PcbRevisionRow):
    pcb: NamedRef
    pcb_description: str
    repository_url: str
    picture: UUID | None
    version: int
    bom_name: str | None  # of the uploaded file
    not_fitted: int  # rows of the file that were left out
    files: list[PcbFileInfo]
    products: list[PcbUse]
    pending: list[PersonRef]
    move: Move | None  # if it was returned
    can_edit: bool
    can_download: bool  # files and the uploaded BOM
    can_download_bom: bool  # with the approved MPNs


def find_revision(pk: UUID) -> PcbRevision:
    revisions = PcbRevision.objects.select_related("pcb", "created_by", "decided_by", "bom_file")
    return get(revisions, pk=pk)


def _revision(user: User, pk: UUID) -> PcbRevisionDetail:
    revision = find_revision(pk)
    pcb, moved = revision.pcb, last_move(revision) if revision.is_open else None
    may_download = user.may(Privilege.PRODUCT_DOWNLOAD)
    return PcbRevisionDetail(
        **dict(revision_ref(revision)),
        replaced=revision.is_replaced,
        notes=revision.notes,
        repository_ref=revision.repository_ref,
        created_at=revision.created_at,
        created_by=person(revision.created_by),
        decided_at=revision.decided_at,
        decided_by=person_or_none(revision.decided_by),
        pcb=NamedRef(id=pcb.pk, name=pcb.name),
        pcb_description=pcb.description,
        repository_url=pcb.repository_url,
        picture=pcb.picture_id,
        version=revision.version,
        bom_name=revision.bom_name if revision.bom_file else None,
        not_fitted=revision.not_fitted,
        files=[
            PcbFileInfo(
                id=one.pk,
                kind=PcbFileKind(one.kind),
                name=one.name,
                size=one.file.size,
                checksum=one.file.checksum,
            )
            for one in revision.files.select_related("file")
        ],
        products=_uses(pcb),
        pending=[person(one) for one in pending(revision)],
        move=move(moved) if moved and moved.step == Step.RETURNED else None,
        can_edit=revision.state == State.DRAFT and user.may(Privilege.PRODUCT_EDIT),
        can_download=may_download,
        can_download_bom=may_download
        and user.may(Privilege.PART_VIEW)
        and revision.state in pcbs.KEPT
        and revision.bom_file is not None,
    )


class PcbRevisionData(BaseModel):
    name: str
    notes: str = ""  # what is new
    repository_ref: str = ""  # a tag or commit


class PcbRevisionChange(PcbRevisionData):
    version: int


def _revision_details(data: PcbRevisionData) -> pcbs.RevisionDetails:
    return pcbs.RevisionDetails(data.name, data.notes, data.repository_ref)


@router.post("/pcbs/{uuid:pcb_id}/revisions", response={201: PcbRevisionDetail})
def start_pcb_revision(request: Request, pcb_id: UUID, data: PcbRevisionData) -> PcbRevisionDetail:
    pcb = get(Pcb, pk=pcb_id)
    revision = pcbs.start_revision(request.user, pcb, _revision_details(data))
    return _revision(request.user, revision.pk)


@router.get("/pcb-revisions/{uuid:revision_id}", response=PcbRevisionDetail)
def get_pcb_revision(request: Request, revision_id: UUID) -> PcbRevisionDetail:
    require(request.user, Privilege.PRODUCT_VIEW)
    return _revision(request.user, revision_id)


@router.put("/pcb-revisions/{uuid:revision_id}", response=PcbRevisionDetail)
def update_pcb_revision(
    request: Request, revision_id: UUID, data: PcbRevisionChange
) -> PcbRevisionDetail:
    revision = find_revision(revision_id)
    pcbs.update_revision(request.user, revision, data.version, _revision_details(data))
    return _revision(request.user, revision_id)


# --- BOM -------------------------------------------------------------------


class BomMpn(BaseModel):
    mpn: MpnInfo
    restriction: str


class BomRow(BaseModel):
    kpn: str  # empty if the file names none
    known: bool  # the part exists
    description: str
    quantity: str
    references: str
    mpns: list[BomMpn]  # approved for the part now
    problem: LineProblem | None
    replaced_by: str | None


class ProblemCount(BaseModel):
    problem: LineProblem
    lines: int


class Bom(BaseModel):
    lines: list[BomRow]
    problems: list[ProblemCount]  # the most frequent first


def _bom_row(line: KnownLine) -> BomRow:
    part = line.part
    return BomRow(
        kpn=line.kpn,
        known=part is not None,
        description=line.description,
        quantity=plain(line.quantity),
        references=line.designators,
        mpns=[
            BomMpn(mpn=mpn_info(use.manufacturer_part), restriction=use.restriction)
            for use in line.uses
        ],
        problem=line.problem,
        replaced_by=part.replaced_by.kpn if part and part.replaced_by else None,
    )


@router.get("/pcb-revisions/{uuid:revision_id}/bom", response=Bom)
def get_bom(request: Request, revision_id: UUID) -> Bom:
    """The lines as they were uploaded, with what PartStudio knows about the parts now."""
    require(request.user, Privilege.PRODUCT_VIEW)
    lines = known_lines(find_revision(revision_id))
    return Bom(
        lines=[_bom_row(line) for line in lines],
        problems=[
            ProblemCount(problem=problem, lines=number) for problem, number in count_problems(lines)
        ],
    )


class BomUpload(BaseModel):
    version: int  # of the revision that the person has seen


@router.post("/pcb-revisions/{uuid:revision_id}/bom", response=PcbRevisionDetail)
def upload_bom(
    request: Request, revision_id: UUID, data: Form[BomUpload], file: File[UploadedFile]
) -> PcbRevisionDetail:
    """Replace the BOM of a draft. A file with problems changes nothing."""
    revision = find_revision(revision_id)
    pcbs.upload_bom(request.user, revision, data.version, name_of(file), content_of(file))
    return _revision(request.user, revision_id)


@router.get("/pcb-revisions/{uuid:revision_id}/bom-file", response={200: None})
def get_bom_file(request: Request, revision_id: UUID) -> FileResponse:
    """The BOM exactly as it was uploaded."""
    require(request.user, Privilege.PRODUCT_DOWNLOAD)
    revision = find_revision(revision_id)
    if revision.bom_file is None:
        raise Missing("There is no BOM yet.")
    return send_file(revision.bom_file, revision.bom_name)


class BomDownloadRow(BaseModel):
    """A BOM as somebody downloaded it, for example for the EMS."""

    id: UUID
    name: str
    at: datetime
    by: PersonRef


def _download(kept: BomDownload) -> BomDownloadRow:
    return BomDownloadRow(id=kept.pk, name=kept.name, at=kept.at, by=person(kept.by))


@router.get("/pcb-revisions/{uuid:revision_id}/bom-downloads", response=list[BomDownloadRow])
def list_bom_downloads(request: Request, revision_id: UUID) -> list[BomDownloadRow]:
    require(request.user, Privilege.PRODUCT_VIEW)
    kept = find_revision(revision_id).downloads.select_related("by")
    return [_download(one) for one in kept]


@router.post("/pcb-revisions/{uuid:revision_id}/bom-downloads", response={201: BomDownloadRow})
def create_bom_download(request: Request, revision_id: UUID) -> BomDownloadRow:
    """Make the BOM with the MPNs approved now, and keep a copy. Then get it by its ID."""
    return _download(pcbs.download_bom(request.user, find_revision(revision_id)))


@router.get("/bom-downloads/{uuid:download_id}", response={200: None})
def get_bom_download(request: Request, download_id: UUID) -> FileResponse:
    require(request.user, Privilege.PRODUCT_DOWNLOAD)
    require(request.user, Privilege.PART_VIEW)
    kept = get(BomDownload.objects.select_related("file"), pk=download_id)
    return send_file(kept.file, kept.name)


# --- Manufacturing files ---------------------------------------------------


class NewPcbFile(BaseModel):
    kind: PcbFileKind


@router.post("/pcb-revisions/{uuid:revision_id}/files", response={201: PcbRevisionDetail})
def add_pcb_file(
    request: Request, revision_id: UUID, data: Form[NewPcbFile], file: File[UploadedFile]
) -> PcbRevisionDetail:
    revision = find_revision(revision_id)
    pcbs.add_file(request.user, revision, data.kind, name_of(file), content_of(file))
    return _revision(request.user, revision_id)


@router.get("/pcb-files/{uuid:file_id}", response={200: None})
def get_pcb_file(request: Request, file_id: UUID) -> FileResponse:
    require(request.user, Privilege.PRODUCT_DOWNLOAD)
    item = get(PcbFile.objects.select_related("file"), pk=file_id)
    return send_file(item.file, item.name)


@router.delete("/pcb-files/{uuid:file_id}", response={204: None})
def remove_pcb_file(request: Request, file_id: UUID) -> HttpResponse:
    pcbs.remove_file(request.user, get(PcbFile.objects.select_related("revision"), pk=file_id))
    return HttpResponse(status=204)


# --- What is different -----------------------------------------------------


class BomLineChange(BaseModel):
    kpn: str
    known: bool
    description: str
    before: str | None  # the quantity, if there was such a line
    after: str | None
    references: list[str]  # of an added or deleted line
    new_references: list[str]  # of a changed line
    old_references: list[str]


class PcbFileChange(BaseModel):
    kind: PcbFileKind
    before: str | None  # the name, if there was such a file
    after: str | None
    same_name: bool  # only the content is new


class PcbChanges(BaseModel):
    """The difference from another revision, by default from the release before."""

    base: PcbRevisionRef
    added: list[BomLineChange]
    changed: list[BomLineChange]
    deleted: list[BomLineChange]
    unchanged: int
    files: list[PcbFileChange]
    unchanged_files: int


class PcbComparisonAnswer(BaseModel):
    changes: PcbChanges | None  # nothing for the first revision
    others: list[PcbRevisionRef]  # that it can be compared with


def _line(change: LineChange) -> BomLineChange:
    return BomLineChange(
        kpn=change.kpn,
        known=change.known,
        description=change.description,
        before=plain(change.before) if change.before is not None else None,
        after=plain(change.after) if change.after is not None else None,
        references=change.references,
        new_references=change.new_references,
        old_references=change.old_references,
    )


def _changes(found: PcbComparison) -> PcbChanges:
    return PcbChanges(
        base=revision_ref(found.base),
        added=[_line(one) for one in found.bom.added],
        changed=[_line(one) for one in found.bom.changed],
        deleted=[_line(one) for one in found.bom.deleted],
        unchanged=found.bom.unchanged,
        files=[
            PcbFileChange(
                kind=PcbFileKind(one.kind),
                before=one.before,
                after=one.after,
                same_name=one.same_name,
            )
            for one in found.files
        ],
        unchanged_files=found.unchanged_files,
    )


@router.get("/pcb-revisions/{uuid:revision_id}/comparison", response=PcbComparisonAnswer)
def compare_pcb_revision(
    request: Request, revision_id: UUID, base_id: UUID | None = None
) -> PcbComparisonAnswer:
    require(request.user, Privilege.PRODUCT_VIEW)
    revision = find_revision(revision_id)
    others = revision.pcb.revisions.filter(state__in=pcbs.KEPT).exclude(pk=revision.pk)
    found = compare_pcb(revision, get(others, pk=base_id) if base_id else None)
    return PcbComparisonAnswer(
        changes=_changes(found) if found else None, others=[revision_ref(one) for one in others]
    )
