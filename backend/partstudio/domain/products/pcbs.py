"""Rules for PCBs, their revisions, BOMs and files, and the release."""

import io
from dataclasses import dataclass
from typing import IO, Any

from django.db import transaction
from django.db.models import QuerySet

from partstudio.core.errors import Conflict, Invalid, need_reason
from partstudio.core.models import lock
from partstudio.domain.products.bom_file import read_bom
from partstudio.domain.products.bom_sheet import bom_sheet
from partstudio.domain.products.models import (
    BomDownload,
    BomLine,
    Pcb,
    PcbFile,
    PcbFileKind,
    PcbRevision,
)
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.files.store import limit_size, store
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State, Step
from partstudio.platform.reviews.steps import begin
from partstudio.platform.reviews.workflow import Evidence, Workflow, workflow_of

KEPT = (State.DRAFT, State.IN_REVIEW, State.APPROVED)
LARGEST_BOM, LARGEST_FILE = 5, 200  # MB


# --- PCBs ------------------------------------------------------------------


@dataclass(frozen=True)
class PcbDetails:
    """What people enter about a PCB."""

    name: str
    description: str = ""
    repository_url: str = ""


def _describe(pcb: Pcb, details: PcbDetails) -> None:
    pcb.name, pcb.description = details.name.strip(), details.description.strip()
    pcb.repository_url = details.repository_url.strip()


def _state(pcb: Pcb) -> dict[str, Any]:
    return {
        "name": pcb.name,
        "description": pcb.description,
        "repository": pcb.repository_url,
    }


@transaction.atomic
def create_pcb(actor: User, details: PcbDetails) -> Pcb:
    require(actor, Privilege.PRODUCT_EDIT)
    pcb = Pcb()
    _describe(pcb, details)
    pcb.save_checked()
    record(actor, "pcb.created", pcb, after=_state(pcb))
    return pcb


@transaction.atomic
def update_pcb(actor: User, pcb: Pcb, version: int, details: PcbDetails, *, reason: str) -> Pcb:
    require(actor, Privilege.PRODUCT_EDIT)
    reason = need_reason(reason)
    pcb = lock(pcb, version)
    before = _state(pcb)
    _describe(pcb, details)
    pcb.version += 1
    pcb.save_checked()
    record_change(actor, "pcb.changed", pcb, before, _state(pcb), reason=reason)
    return pcb


# --- Revisions -------------------------------------------------------------


@dataclass(frozen=True)
class RevisionDetails:
    """What people enter about a revision."""

    name: str
    notes: str = ""  # what is new
    repository_ref: str = ""  # a tag or commit


def _describe_revision(revision: PcbRevision, details: RevisionDetails) -> None:
    revision.name, revision.notes = details.name.strip(), details.notes.strip()
    revision.repository_ref = details.repository_ref.strip()


def _revision_state(revision: PcbRevision) -> dict[str, Any]:
    return {
        "revision": revision.name,
        "what_is_new": revision.notes,
        "tag_or_commit": revision.repository_ref,
    }


def _choose_current(pcb: Pcb) -> None:
    """The newest release is built, or the latest draft of a PCB that was never released."""
    kept = pcb.revisions.filter(state__in=KEPT)
    released = kept.filter(state=State.APPROVED).order_by("-decided_at")
    pcb.current = released.first() or kept.order_by("-created_at").first()
    pcb.save(update_fields=["current"])


@transaction.atomic
def start_revision(actor: User, pcb: Pcb, details: RevisionDetails) -> PcbRevision:
    require(actor, Privilege.PRODUCT_EDIT)
    pcb = lock(pcb)
    revision = PcbRevision(pcb=pcb)
    _describe_revision(revision, details)
    begin(actor, revision)
    _choose_current(pcb)
    record(actor, "pcb_revision.started", revision, after=_revision_state(revision))
    return revision


@transaction.atomic
def update_revision(
    actor: User, revision: PcbRevision, version: int, details: RevisionDetails
) -> PcbRevision:
    require(actor, Privilege.PRODUCT_EDIT)
    revision = workflow_of(revision).acquire_draft(actor, revision, version)
    before = _revision_state(revision)
    _describe_revision(revision, details)
    revision.save_checked()
    record_change(actor, "pcb_revision.edited", revision, before, _revision_state(revision))
    return revision


# --- BOM and manufacturing files -------------------------------------------


def _bom_state(revision: PcbRevision) -> dict[str, Any]:
    return {
        "file": revision.bom_name,
        "checksum": revision.bom_file.checksum if revision.bom_file else "",
        "lines": revision.lines.count(),
        "not_fitted": revision.not_fitted,
    }


def upload_bom(
    actor: User, revision: PcbRevision, version: int, name: str, upload: IO[bytes]
) -> PcbRevision:
    """Replace the BOM of a draft. A file with problems changes nothing."""
    require(actor, Privilege.PRODUCT_EDIT)
    limit_size(upload, LARGEST_BOM, "A BOM file")
    bom = read_bom(upload.read())
    stored = store(upload)
    with transaction.atomic():
        revision = workflow_of(revision).acquire_draft(actor, revision, version)
        before = _bom_state(revision) if revision.bom_file else None
        revision.lines.all().delete()
        BomLine.objects.bulk_create(
            BomLine(
                revision=revision,
                kpn=row.kpn,
                quantity=row.quantity,
                designators=", ".join(row.designators),
                description=row.description,
            )
            for row in bom.rows
        )
        revision.bom_file, revision.bom_name = stored, name
        revision.not_fitted = bom.not_fitted
        revision.save_checked()
        after = _bom_state(revision)
        record(actor, "pcb_revision.bom_uploaded", revision, before=before, after=after)
    return revision


def _file_state(item: PcbFile) -> dict[str, Any]:
    return {
        "file": item.name,
        "kind": item.get_kind_display(),
        "checksum": item.file.checksum,
    }


def add_file(
    actor: User, revision: PcbRevision, kind: PcbFileKind, name: str, upload: IO[bytes]
) -> PcbFile:
    require(actor, Privilege.PRODUCT_EDIT)
    limit_size(upload, LARGEST_FILE, "A file")
    stored = store(upload)
    with transaction.atomic():
        revision = workflow_of(revision).acquire_draft(actor, revision)
        item = PcbFile(revision=revision, kind=kind, name=name, file=stored).save_checked()
        revision.save()
        record(actor, "pcb_revision.file_added", revision, after=_file_state(item))
    return item


@transaction.atomic
def remove_file(actor: User, item: PcbFile) -> None:
    require(actor, Privilege.PRODUCT_EDIT)
    revision = workflow_of(item.revision).acquire_draft(actor, item.revision)
    item = lock(item)
    record(actor, "pcb_revision.file_removed", revision, before=_file_state(item))
    item.delete()
    revision.save()


def download_bom(actor: User, revision: PcbRevision) -> BomDownload:
    """The BOM with the MPNs approved now. PartStudio keeps exactly what was handed out."""
    require(actor, Privilege.PRODUCT_DOWNLOAD)
    require(actor, Privilege.PART_VIEW)
    if revision.state == State.DISCARDED or not revision.bom_file:
        raise Conflict("There is no BOM to download.")
    name, content = bom_sheet(revision)
    stored = store(io.BytesIO(content))
    with transaction.atomic():
        kept = BomDownload.objects.create(revision=revision, name=name, file=stored, by=actor)
        after = {"file": name, "checksum": stored.checksum}
        record(actor, "pcb_revision.bom_downloaded", revision, after=after)
    return kept


# --- Release ---------------------------------------------------------------


class PcbWorkflow(Workflow[PcbRevision]):
    model = PcbRevision
    view, edit = Privilege.PRODUCT_VIEW, Privilege.PRODUCT_EDIT
    send, decide = Privilege.PRODUCT_EDIT, Privilege.PRODUCT_RELEASE
    area = ("products", "Products and PCBs")
    words = {Step.APPROVED: "PCB revision released"}

    def shown(self) -> QuerySet[PcbRevision]:
        return PcbRevision.objects.select_related("pcb")

    def about(self, subject: PcbRevision) -> str:
        return subject.pcb.description

    def lock(self, subject: PcbRevision) -> PcbRevision:
        lock(subject.pcb)
        return lock(subject)

    def check_ready(self, subject: PcbRevision) -> None:
        """Without a BOM, nobody would see where its parts are used."""
        if not subject.bom_file_id:
            raise Invalid("Upload the BOM first.")

    def check_discard(self, subject: PcbRevision) -> None:
        others = subject.pcb.revisions.filter(state__in=KEPT).exclude(pk=subject.pk)
        if subject.pcb.uses.exists() and not others.exists():
            raise Conflict("A product uses this PCB. Remove it there first.")

    def approved(self, actor: User, subject: PcbRevision) -> Evidence:
        _choose_current(subject.pcb)
        files = [_file_state(item) for item in subject.files.select_related("file")]
        content = {**_revision_state(subject), "bom": _bom_state(subject), "files": files}
        return Evidence(snapshot=content)

    def ended(self, actor: User, subject: PcbRevision, text: str) -> None:
        _choose_current(subject.pcb)
