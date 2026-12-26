"""Rules for changes of the CAD data: what a part gets, what is new in the library, the approval."""

import io
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.db import models, transaction
from django.db.models import Exists, OuterRef, Q, QuerySet

from partstudio.core.errors import Conflict, Invalid, NeedsConfirmation, Outdated
from partstudio.core.models import lock
from partstudio.domain.cad.fitting import newest, pairs_of
from partstudio.domain.cad.kicad.footprints import Footprint, with_models
from partstudio.domain.cad.models import (
    Assignment,
    CadRevision,
    ItemKind,
    ItemVersion,
    LibraryItem,
    PartCad,
    Tool,
)
from partstudio.domain.cad.queries import contents_of
from partstudio.domain.cad.uploads import MOST, File, Found, Upload, found_footprint, read_files
from partstudio.domain.parts import revisions as parts
from partstudio.domain.parts.models import Part, PartRevision
from partstudio.platform.audit.log import differing, record, record_change
from partstudio.platform.files.models import StoredFile
from partstudio.platform.files.store import open_file, store
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.jobs.schedule import request
from partstudio.platform.reviews.models import OPEN, State
from partstudio.platform.reviews.steps import begin
from partstudio.platform.reviews.workflow import Evidence, Workflow, workflow_of

VIEWS, PACKAGE, GIT = "cad.views", "cad.package", "cad.git"  # jobs, see `tasks`
NO_FOOTPRINT = "Upload the footprint too. It says where the 3D model is."


class SameName(models.TextChoices):
    """What to do with a file if the library has something else with this name."""

    ASK = "ask", "Ask"
    NEW_VERSION = "new_version", "Use it as the new version for all parts"
    KEEP = "keep", "Use what is in the library"


@dataclass(frozen=True)
class Choice:
    """What people choose for a part."""

    symbol: LibraryItem | None
    footprint: LibraryItem | None
    value: str = ""
    change_reason: str = ""


# --- A part ----------------------------------------------------------------


def open_cad(part: Part, tool: str = Tool.KICAD) -> CadRevision | None:
    return CadRevision.objects.filter(part=part, tool=tool, state__in=OPEN).first()


def approved_cad(part: Part, tool: str = Tool.KICAD) -> Assignment | None:
    known = PartCad.objects.filter(part=part, tool=tool)
    found = known.select_related("current__symbol", "current__footprint").first()
    return found.current if found else None


def upload_for_part(
    actor: User,
    part: Part,
    version: int | None,
    files: Iterable[File],
    *,
    symbol: str = "",
    same_name: SameName = SameName.ASK,
) -> CadRevision:
    """Take a symbol, a footprint and 3D models for a part. The first upload starts a draft."""
    require(actor, Privilege.CAD_EDIT)
    upload, base = read_files(files, single=True, symbol=symbol), None
    if upload.models:
        base = _footprint_of(part)
        upload = _with_new_models(upload, base)
    stored = _store(upload)
    with transaction.atomic():
        revision, assignment = _draft_for(actor, part, version)
        _still_the_newest(revision, base)
        for item in _put_all(actor, revision, upload, stored, same_name):
            setattr(assignment, item.kind, item)
        assignment.save_checked()
        _drop_unused(revision, assignment)
        revision.save()
    return revision


def choose_for_part(actor: User, part: Part, version: int | None, choice: Choice) -> CadRevision:
    """Use what is in the library. The first choice starts a draft."""
    require(actor, Privilege.CAD_EDIT)
    with transaction.atomic():
        revision, assignment = _draft_for(actor, part, version)
        before = _assigned(assignment) | {"change_reason": revision.change_reason}
        for kind, item in (("symbol", choice.symbol), ("footprint", choice.footprint)):
            if item and (item.kind != kind or item.pk not in newest([item.pk])):
                raise Invalid(fields={kind: "This is not in the library."})
            setattr(assignment, kind, item)
        assignment.value = choice.value.strip()
        revision.change_reason = choice.change_reason.strip()
        assignment.save_checked()
        _drop_unused(revision, assignment)
        revision.save_checked()
        after = _assigned(assignment) | {"change_reason": revision.change_reason}
        record_change(actor, "cad_revision.edited", revision, before, after)
    return revision


def _draft_for(actor: User, part: Part, version: int | None) -> tuple[CadRevision, Assignment]:
    """The open draft of a part, or a new one that begins with what is approved."""
    part = lock(part)
    if draft := open_cad(part):
        if version is None:
            raise Outdated()
        draft = workflow_of(draft).acquire_draft(actor, draft, version)
        return draft, draft.assignments.select_related("part", "symbol", "footprint").get()
    if version is not None:
        raise Outdated()
    if part.current_id is None:
        first = parts.open_revision(part)
        if first is None:
            raise Conflict("This part was given up.")
        if first.state == State.IN_REVIEW:
            raise Conflict("The part is waiting for its approval. Take it back to add CAD data.")
    draft = begin(actor, CadRevision(part=part))
    known = approved_cad(part)
    assignment = Assignment(revision=draft, part=part)
    if known:
        assignment.symbol, assignment.footprint = known.symbol, known.footprint
        assignment.value = known.value
    assignment.save_checked()
    record(actor, "cad_revision.started", draft)
    return draft, assignment


def _footprint_of(part: Part) -> ItemVersion:
    """The footprint that a 3D model without one belongs to."""
    draft = open_cad(part)
    assignment = draft.assignments.get() if draft else approved_cad(part)
    if assignment is None or assignment.footprint is None:
        raise Invalid(NO_FOOTPRINT)
    mine = draft.versions.filter(item=assignment.footprint).first() if draft else None
    version = mine or newest([assignment.footprint.pk]).get(assignment.footprint.pk)
    if version is None:
        raise Invalid(NO_FOOTPRINT)
    return version


def _drop_unused(revision: CadRevision, assignment: Assignment) -> None:
    """What was uploaded for the part and then replaced by something else."""
    used = [assignment.symbol_id, assignment.footprint_id]
    for version in revision.versions.exclude(item__in=[pk for pk in used if pk]):
        _remove(version)


# --- The library -----------------------------------------------------------


def change_library(
    actor: User, change_reason: str, files: Iterable[File], *, same_name: SameName = SameName.ASK
) -> CadRevision:
    """Begin a change without a part: new versions, or symbols and footprints for later."""
    require(actor, Privilege.CAD_EDIT)
    return _begin_change(actor, change_reason, read_files(files), same_name)


def new_version(
    actor: User, item: LibraryItem, change_reason: str, files: Iterable[File]
) -> CadRevision:
    """Begin a change with a new version of one symbol or footprint."""
    require(actor, Privilege.CAD_EDIT)
    is_symbol, base = item.kind == ItemKind.SYMBOL, None
    upload = read_files(files, single=True, symbol=item.name if is_symbol else "")
    if upload.models and not is_symbol:
        base = item.shown
        upload = _with_new_models(upload, base)
    if [(found.kind, found.name) for found in upload.items] != [(item.kind, item.name)]:
        raise Invalid(f"These files do not have the {item.kind} {item}.")
    return _begin_change(actor, change_reason, upload, SameName.NEW_VERSION, base)


def _begin_change(
    actor: User,
    change_reason: str,
    upload: Upload,
    same_name: SameName,
    base: ItemVersion | None = None,
) -> CadRevision:
    if not change_reason.strip():
        raise Invalid(fields={"change_reason": "Say what is new."})
    stored = _store(upload)
    with transaction.atomic():
        revision = begin(actor, CadRevision(change_reason=change_reason.strip()))
        record(actor, "cad_revision.started", revision)
        _still_the_newest(revision, base)
        _add(actor, revision, upload, stored, same_name)
    return revision


def upload_to_change(
    actor: User,
    revision: CadRevision,
    version: int,
    files: Iterable[File],
    *,
    same_name: SameName = SameName.ASK,
) -> CadRevision:
    require(actor, Privilege.CAD_EDIT)
    upload = read_files(files)
    stored = _store(upload)
    with transaction.atomic():
        revision = _acquire_change(actor, revision, version)
        _add(actor, revision, upload, stored, same_name)
        revision.save()
    return revision


@transaction.atomic
def rename_change(
    actor: User, revision: CadRevision, version: int, change_reason: str
) -> CadRevision:
    require(actor, Privilege.CAD_EDIT)
    revision = _acquire_change(actor, revision, version)
    before = {"change_reason": revision.change_reason}
    revision.change_reason = change_reason.strip()
    if not revision.change_reason:
        raise Invalid(fields={"change_reason": "Say what is new."})
    revision.save_checked()
    after = {"change_reason": revision.change_reason}
    record_change(actor, "cad_revision.edited", revision, before, after)
    return revision


@transaction.atomic
def remove_from_change(actor: User, version: ItemVersion) -> CadRevision:
    """Take a symbol or footprint out of a change of the library."""
    require(actor, Privilege.CAD_EDIT)
    revision = _acquire_change(actor, version.revision, None)
    version = lock(version)
    record(actor, "cad_revision.file_removed", revision, before={"files": [_in_words(version)]})
    _remove(version)
    revision.save()
    return revision


def _acquire_change(actor: User, revision: CadRevision, version: int | None) -> CadRevision:
    revision = workflow_of(revision).acquire_draft(actor, revision, version)
    if revision.part_id:
        raise Conflict("This belongs to a part. Change it on the page of the part.")
    return revision


def _add(
    actor: User,
    revision: CadRevision,
    upload: Upload,
    stored: Mapping[str, StoredFile],
    same_name: SameName,
) -> None:
    if upload.models:
        raise Invalid(NO_FOOTPRINT)
    if not upload.items:
        raise Invalid("Upload a symbol or a footprint.")
    before = set(revision.versions.values_list("item", flat=True))
    items = _put_all(actor, revision, upload, stored, same_name)
    now = set(revision.versions.values_list("item", flat=True))
    if not before and not now:
        known = ", ".join(item.name for item in items[:5])
        raise Invalid(f"The library already has exactly this: {known}.")
    if len(now) > MOST:
        raise Invalid(f"A change can have at most {MOST} symbols and footprints.")


# --- Files -----------------------------------------------------------------


def _with_new_models(upload: Upload, version: ItemVersion) -> Upload:
    """Put the 3D models into a footprint that is already there."""
    with open_file(version.file) as stream:
        footprint = Footprint(version.item.name, 0, stream.read().decode().strip())
    found = found_footprint(with_models(footprint, upload.models), next(iter(upload.models)))
    return Upload([*upload.items, found])


def _still_the_newest(revision: CadRevision, base: ItemVersion | None) -> None:
    """Otherwise the change would undo what somebody else did in the meantime."""
    if base is None:
        return
    base = lock(base)
    mine = revision.versions.filter(item=base.item_id).first()
    if (mine or newest([base.item_id]).get(base.item_id)) != base:
        raise Outdated()


def _store(upload: Upload) -> dict[str, StoredFile]:
    """Keep the contents, by fingerprint. What the library has already is not stored again."""
    wanted = {found.fingerprint: found for found in upload.items}
    known = ItemVersion.objects.filter(fingerprint__in=wanted).select_related("file")
    stored = {version.fingerprint: version.file for version in known}
    for fingerprint, found in wanted.items():
        if fingerprint not in stored:
            stored[fingerprint] = store(io.BytesIO(found.content))
    return stored


def _put_all(
    actor: User,
    revision: CadRevision,
    upload: Upload,
    stored: Mapping[str, StoredFile],
    same_name: SameName,
) -> list[LibraryItem]:
    """Bring everything into the change. Asks about all doubtful names at once."""
    items, doubts, added = [], [], []
    # Always in the same order, so that two uploads cannot block each other.
    for found in sorted(upload.items, key=lambda found: (found.kind, found.name.casefold())):
        item, version, known = _put(revision, found, stored[found.fingerprint], same_name)
        items.append(item)
        if known:
            doubts.append(known)
        elif version:
            added.append(f"{_in_words(version)} from {version.file_name}")
    if doubts:
        raise NeedsConfirmation(
            [_same_name(item, count) for item, count in doubts],
            {"same_names": [{"kind": i.kind, "name": i.name, "parts": n} for i, n in doubts]},
        )
    if added:
        record(actor, "cad_revision.files_added", revision, after={"files": added})
        request(VIEWS)
    return items


def _same_name(item: LibraryItem, parts: int) -> str:
    used = f" {parts} parts use it." if parts > 1 else " One part uses it." if parts else ""
    return f"The library already has another {item.kind} {item.name}.{used}"


def _put(
    revision: CadRevision, found: Found, file: StoredFile, same_name: SameName
) -> tuple[LibraryItem, ItemVersion | None, tuple[LibraryItem, int] | None]:
    """The item for a file, its new version if there is one, and what has to be asked."""
    content = {
        "file": file,
        "file_name": found.file_name[:255],
        "fingerprint": found.fingerprint,
        "facts": found.facts,
    }
    known = LibraryItem.objects.filter(tool=revision.tool, kind=found.kind)
    item = known.select_for_update(of=("self",)).filter(name__iexact=found.name).first()
    if item is None:
        return _new_item(revision, found, content)
    if item.name != found.name:
        raise Invalid(f"The library already has {item.name}, with other capital letters.")
    waiting = item.versions.filter(revision__state__in=OPEN).select_related("revision__part")
    version = waiting.first()
    if version and version.revision_id == revision.pk:
        if version.fingerprint == found.fingerprint:
            return item, None, None
        for name, value in content.items():
            setattr(version, name, value)
        return item, version.save_checked(), None
    latest = version or item.current
    if latest and latest.fingerprint == found.fingerprint:
        return item, None, None
    if version:
        raise Conflict(f"{item} is already being changed: {version.revision}.")
    if item.current and same_name == SameName.KEEP:
        return item, None, None
    if item.current and same_name == SameName.ASK:
        return item, None, (item, count_parts([item])[item.pk])
    number = item.versions.all()[0].number + 1
    version = ItemVersion(item=item, number=number, revision=revision, **content).save_checked()
    if item.current is None:
        item.shown = version
        item.save()
    return item, version, None


def _new_item(
    revision: CadRevision, found: Found, content: dict[str, Any]
) -> tuple[LibraryItem, ItemVersion, None]:
    item = LibraryItem(tool=revision.tool, kind=found.kind, name=found.name)
    version = ItemVersion(item=item, number=1, revision=revision, **content)
    # The two refer to each other. The database checks that at the end of the transaction.
    item.shown = version
    item.save_checked(exclude=("shown",))
    version.save_checked(exclude=("item",))
    return item, version, None


def _remove(version: ItemVersion) -> None:
    """Delete a version of a draft, and the item if there is nothing else of it."""
    item = lock(version.item)
    older = item.versions.exclude(pk=version.pk).first()
    if older is None:
        chosen = Assignment.objects.filter(Q(symbol=item) | Q(footprint=item))
        if other := chosen.exclude(revision=version.revision).select_related("part").first():
            raise Conflict(f"{item} is also chosen for {other.part}. Change that first.")
        item.delete()
        return
    if item.shown_id == version.pk:
        item.shown = older
        item.save()
    version.delete()


def count_parts(items: Collection[LibraryItem]) -> Counter[Any]:
    """How many parts use each of these symbols and footprints."""
    counted: Counter[Any] = Counter()
    for kind in ItemKind.values:
        rows = PartCad.objects.filter(**{f"current__{kind}__in": items})
        counted.update(rows.values_list(f"current__{kind}", flat=True))
    return counted


# --- What the audit log says -----------------------------------------------


def _in_words(version: ItemVersion) -> str:
    return f"{version.item.get_kind_display()} {version}"


def _version_state(version: ItemVersion) -> dict[str, Any]:
    return {
        "kind": version.item.kind,
        "name": version.item.name,
        "version": version.number,
        "file": version.file_name,
        "checksum": version.file.checksum,
    }


def _assigned(assignment: Assignment | None) -> dict[str, Any]:
    if assignment is None:
        return {}
    return {
        "symbol": str(assignment.symbol or ""),
        "footprint": str(assignment.footprint or ""),
        "value": assignment.value,
    }


# --- Approval --------------------------------------------------------------


class CadWorkflow(Workflow[CadRevision]):
    model = CadRevision
    view, edit = Privilege.PART_VIEW, Privilege.CAD_EDIT
    send, decide = Privilege.CAD_EDIT, Privilege.CAD_APPROVE
    goes_with = PartRevision.AUDIT_TYPE
    area = ("cad", "CAD data")

    def shown(self) -> QuerySet[CadRevision]:
        return CadRevision.objects.select_related("part__shown")

    def about(self, subject: CadRevision) -> str:
        return subject.part.shown.description if subject.part else ""

    def lock(self, subject: CadRevision) -> CadRevision:
        if subject.part:
            lock(subject.part)
        return lock(subject)

    def check_ready(self, subject: CadRevision) -> None:
        self._check_content(subject)
        pairs = pairs_of(subject)
        problems = [
            f"{pair}: {error}" if len(pairs) > 1 else error
            for pair in pairs
            for error in pair.findings.errors
        ]
        if problems:
            raise Invalid(problems[0]) if len(problems) == 1 else Invalid(rows=problems)

    def _check_content(self, subject: CadRevision) -> None:
        new = subject.versions.select_related("item")
        if not subject.part:
            if not new:
                raise Invalid("Upload a symbol or a footprint.")
            return
        assignment = subject.assignments.select_related("symbol", "footprint").get()
        if not assignment.symbol:
            raise Invalid("Upload a symbol, or choose one from the library.")
        chosen = [item for item in (assignment.symbol, assignment.footprint) if item]
        there = newest([item.pk for item in chosen])
        for item in chosen:
            if item.pk not in there:
                raise Invalid(f"{item} is not in the library. Upload it, or choose another one.")
        approved = approved_cad(subject.part)
        if approved and not new and _assigned(approved) == _assigned(assignment):
            raise Invalid("Nothing was changed.")
        replaces = approved or any(version.item.current_id for version in new)
        if replaces and not subject.change_reason:
            raise Invalid(fields={"change_reason": "Say what is new."})

    def obstacle(self, actor: User, subject: CadRevision) -> str:
        own = set(subject.versions.values_list("item", flat=True))
        for assignment in subject.assignments.select_related("symbol", "footprint"):
            for item in (assignment.symbol, assignment.footprint):
                if item and item.current_id is None and item.pk not in own:
                    return f"{item} is not approved yet. Approve “{item.shown.revision}” first."
        return ""

    def blocked(self, actor: User) -> Q:
        waits = Assignment.objects.filter(revision=OuterRef("pk"))
        missing = Q()
        for kind in ItemKind.values:
            own = ItemVersion.objects.filter(revision=OuterRef("revision"), item=OuterRef(kind))
            new = Q(**{f"{kind}__isnull": False, f"{kind}__current": None})
            missing |= new & ~Q(Exists(own))
        return Q(Exists(waits.filter(missing)))

    # The CAD data of a new part is approved together with the part.

    def belongs_to(self, subject: CadRevision) -> PartRevision | None:
        if subject.is_open and subject.part and subject.part.current_id is None:
            return parts.open_revision(subject.part)
        return None

    def on_their_own(self, records: QuerySet[CadRevision]) -> QuerySet[CadRevision]:
        return records.exclude(part__isnull=False, part__current=None)

    def following(self, leader: Any) -> QuerySet[CadRevision]:
        return CadRevision.objects.filter(
            state__in=OPEN, part__current=None, part__revisions=leader
        ).select_related("part")

    def approved(self, actor: User, subject: CadRevision) -> Evidence:
        """The new versions are valid for all parts, and the part has its CAD data."""
        versions = list(contents_of(subject))
        items = LibraryItem.objects.select_for_update(of=("self",)).order_by("pk")
        locked = {item.pk: item for item in items.filter(versions__in=versions)}
        for version in versions:
            item = locked[version.item_id]
            item.current = item.shown = version
            item.save()
        if versions:
            request(PACKAGE)
            request(GIT)
        new = {"files": [_in_words(version) for version in versions]} if versions else {}
        content: dict[str, Any] = {
            "change_reason": subject.change_reason,
            "files": [_version_state(version) for version in versions],
        }
        if not subject.part:
            return Evidence(after=new, snapshot=content)
        assignment = subject.assignments.select_related("symbol", "footprint").get()
        known = approved_cad(subject.part)
        PartCad.objects.update_or_create(
            part=subject.part, tool=subject.tool, defaults={"current": assignment}
        )
        before, after = differing(_assigned(known), _assigned(assignment))
        return Evidence(
            before=before if known else None,
            after=after | new,
            snapshot=_assigned(assignment) | content,
        )
