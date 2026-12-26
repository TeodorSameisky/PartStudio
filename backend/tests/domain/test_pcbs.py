import io
from decimal import Decimal

import pytest
from django.db import DatabaseError, transaction
from openpyxl import load_workbook

from partstudio.core.errors import Conflict, Denied, Invalid, Outdated
from partstudio.domain.parts.avl import propose_mpn
from partstudio.domain.parts.revisions import stop_using
from partstudio.domain.products.bom import count_problems, known_lines
from partstudio.domain.products.comparison import compare_pcb
from partstudio.domain.products.models import (
    BomDownload,
    BomLine,
    Pcb,
    PcbFile,
    PcbFileKind,
    PcbRevision,
)
from partstudio.domain.products.pcbs import (
    PcbDetails,
    RevisionDetails,
    add_file,
    create_pcb,
    download_bom,
    remove_file,
    start_revision,
    update_pcb,
    update_revision,
    upload_bom,
)
from partstudio.domain.products.products import ProductDetails, add_pcb, create_product, remove_use
from partstudio.domain.products.queries import events_of_pcb, find_pcbs
from partstudio.platform.files.models import StoredFile
from partstudio.platform.files.store import open_file
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.steps import (
    approve,
    candidates,
    discard,
    send_back,
    submit,
)
from partstudio.platform.reviews.workflow import workflow_of
from tests import world


@pytest.fixture
def pcb(ada):
    return create_pcb(ada, PcbDetails("Control"))


# --- PCBs ------------------------------------------------------------------


def test_names_are_unique(ada, pcb):
    with pytest.raises(Invalid, match="already a PCB"):
        create_pcb(ada, PcbDetails("CONTROL"))


def test_only_web_links_lead_to_the_repository(ada):
    with pytest.raises(Invalid) as error:
        create_pcb(ada, PcbDetails("X", repository_url="javascript:alert(1)"))
    assert list(error.value.fields) == ["repository_url"]


def test_changes_need_a_reason_and_the_seen_version(ada, pcb):
    with pytest.raises(Invalid, match="why"):
        update_pcb(ada, pcb, 1, PcbDetails("Control 2"), reason=" ")
    update_pcb(ada, pcb, 1, PcbDetails("Control 2"), reason="New name")
    with pytest.raises(Outdated):
        update_pcb(ada, pcb, 1, PcbDetails("Control 3"), reason="x")
    assert list(find_pcbs(query="control 2")) == [pcb]


# --- Release ---------------------------------------------------------------


def test_a_release_needs_a_bom_and_a_current_view(ada, ben, pcb):
    revision = start_revision(ada, pcb, RevisionDetails("A"))
    with pytest.raises(Invalid, match="BOM first"):
        submit(ada, revision, revision.version)
    bom = world.file("KPN,Qty\n1102-001,1\n")
    revision = upload_bom(ada, revision, revision.version, "bom.csv", bom)
    revision = submit(ada, revision, revision.version)
    with pytest.raises(Outdated):  # ben has not seen the BOM yet
        approve(ben, revision, 1)
    with pytest.raises(Denied):
        approve(ada, revision, revision.version)
    released = approve(ben, revision, revision.version, text="First series")
    assert (released.decided_by, released.state) == (ben, State.APPROVED)
    event = events_of_pcb(pcb).latest("at")
    assert event.reason == "First series" and event.snapshot["bom"]["lines"] == 1


def test_nobody_releases_a_revision_they_worked_on(make_user, ben, settings):
    both = ("part.view", "product.view", "product.edit", "product.release")
    ann, joe, kim = make_user("ann", *both), make_user("joe", *both), make_user("kim", *both)
    revision = start_revision(ann, create_pcb(ann, PcbDetails("Control")), RevisionDetails("A"))
    bom = world.file("KPN,Qty\n1102-001,1\n")
    revision = upload_bom(joe, revision, revision.version, "bom.csv", bom)
    item = add_file(kim, revision, PcbFileKind.OTHER, "a.txt", world.file("x"))
    remove_file(kim, item)
    revision.refresh_from_db()
    revision = submit(ann, revision, revision.version)
    assert candidates(workflow_of(revision), revision).approvers == [ben]
    for person in (ann, joe, kim):
        with pytest.raises(Denied, match="someone else"):
            approve(person, revision, revision.version)
        with pytest.raises(Denied, match="someone else"):
            send_back(person, revision, revision.version, text="No")
    assert approve(ben, revision, revision.version).is_approved
    settings.ALLOW_SELF_APPROVAL = True
    assert world.released_board(ann, ann, revision.pcb, "B", {"1102-001": 1}).is_approved


def test_a_released_revision_is_fixed(ada, ben):
    revision = world.released_board(ada, ben, "Control", "A", {"1102-001": 1})
    bom = world.file("KPN,Qty\n1,1\n")
    for change in (
        lambda: upload_bom(ada, revision, revision.version, "bom.csv", bom),
        lambda: add_file(ada, revision, PcbFileKind.OTHER, "x", world.file("x")),
        lambda: update_revision(ada, revision, revision.version, RevisionDetails("Z")),
    ):
        with pytest.raises(Conflict, match="already decided"):
            change()
    stored = StoredFile.objects.first()
    for change in (
        lambda: PcbRevision.objects.update(notes="x"),
        lambda: PcbRevision.objects.all().delete(),
        lambda: BomLine.objects.update(quantity=5),
        lambda: BomLine.objects.all().delete(),
        lambda: BomLine.objects.create(revision=revision, kpn="1", quantity=1),
        lambda: PcbFile.objects.create(revision=revision, kind="other", name="x", file=stored),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()


def test_a_revision_waits_unchanged(ada, ben):
    revision = world.new_board(ada, "Control", "A", {"1": 1})
    revision = submit(ada, revision, revision.version)
    with pytest.raises(Conflict, match="waiting for approval"):
        update_revision(ada, revision, revision.version, RevisionDetails("A", "New"))
    revision = send_back(ben, revision, revision.version, text="Notes are missing")
    revision = update_revision(ada, revision, revision.version, RevisionDetails("A", "New"))
    assert revision.notes == "New"


def test_a_bad_bom_keeps_the_old_one(ada):
    revision = world.new_board(ada, "Control", "A", {"1102-001": 1})
    bad = world.file("KPN,Qty\n1102-002,x\n")
    with pytest.raises(Invalid) as error:
        upload_bom(ada, revision, revision.version, "bom.csv", bad)
    assert error.value.rows == ["Row 2: “x” is not a quantity."]
    assert [line.kpn for line in revision.lines.all()] == ["1102-001"]


def test_files_are_stored_once(ada):
    first = world.new_board(ada, "Control", "A", {"1": 1})
    second = world.new_board(ada, "Power", "A", {"1": 1})
    before = StoredFile.objects.count()
    kind = PcbFileKind.FABRICATION
    item = add_file(ada, first, kind, "gerber.zip", world.file("same"))
    add_file(ada, second, kind, "gerber.zip", world.file("same"))
    assert StoredFile.objects.count() == before + 1
    with pytest.raises(Invalid, match="exists already"):
        add_file(ada, first, kind, "GERBER.zip", world.file("new"))
    remove_file(ada, item)
    assert not first.files.exists() and second.files.exists()


def test_the_newest_release_is_built(ada, ben, pcb):
    def current():
        pcb.refresh_from_db()
        return pcb.current

    a = world.new_board(ada, pcb, "A", {"1102-001": 1})
    b = world.new_board(ada, pcb, "B", {"1102-001": 2})
    assert current() == b  # never released: the latest draft
    a = world.approve_it(ada, ben, a)
    assert current() == a and not a.is_replaced
    b = world.approve_it(ada, ben, b)
    a = PcbRevision.objects.get(pk=a.pk)
    assert current() == b and a.is_replaced


def test_discarding_a_draft(ada, ben):
    revision = world.new_board(ada, "Control", "A", {"1102-001": 1})
    pcb = Pcb.objects.get()
    product = create_product(ada, ProductDetails("X-10"))
    use = add_pcb(ada, product, pcb)
    with pytest.raises(Denied):
        discard(ben, revision, revision.version, text="Wrong")
    with pytest.raises(Conflict, match="product uses this PCB"):
        discard(ada, revision, revision.version, text="Wrong")
    remove_use(ada, use, reason="Wrong")
    revision = discard(ada, revision, revision.version, text="Wrong")
    pcb.refresh_from_db()
    assert revision.state == State.DISCARDED and pcb.current is None
    with pytest.raises(Conflict, match="no revision yet"):
        add_pcb(ada, product, pcb)
    with pytest.raises(Conflict, match="already decided"):
        upload_bom(ada, revision, revision.version, "b.csv", world.file("KPN,Qty\n1,1\n"))
    with pytest.raises(DatabaseError), transaction.atomic():
        PcbRevision.objects.filter(pk=revision.pk).update(state="draft")
    second = world.released_board(ada, ben, pcb, "A", {"1102-001": 1})  # the name is free again
    pcb.refresh_from_db()
    assert pcb.current == second


# --- What the BOM says about its parts -------------------------------------


def test_problems_of_the_lines(ada, ben, resistors):
    good, old, bare, bad = (
        world.approved_part(ada, ben, resistors, text) for text in ("Good", "Old", "Bare", "Bad")
    )
    draft, gone = (world.new_part(ada, resistors, text) for text in ("Draft", "Discarded"))
    discard(ada, gone.shown, 1, text="Not needed")
    world.use_mpn(ada, ben, good, world.approved_mpn(ada, ben, "GOOD", status="active"))
    world.use_mpn(ada, ben, old, world.approved_mpn(ada, ben, "OLD", status="obsolete"))
    stop_using(ada, bad, reason="Weak")
    text = "KPN,Qty,Reference\n" + "".join(
        f"{kpn},1,{ref}\n"
        for kpn, ref in (
            *((good.kpn, "R1"), (old.kpn, "R2"), (bare.kpn, "R3"), (bad.kpn, "R4")),
            *((draft.kpn, "R5"), (gone.kpn, "R9")),
            *(("9999-001", "R6"), ("9999-002", "R7"), ("", "R8")),
        )
    )
    lines = known_lines(world.new_board(ada, "Control", "A", text))
    assert [line.problem for line in lines] == [
        *(None, "obsolete", "no_mpn", "do_not_use", "not_approved", "not_approved"),
        *("unknown_number", "unknown_number", "no_number"),
    ]
    assert [line.description for line in lines[:2]] == ["Good", "Old"]
    assert count_problems(lines)[:2] == [("not_approved", 2), ("unknown_number", 2)]


def sheet_rows(download: BomDownload):
    with open_file(download.file) as stream:
        sheet = load_workbook(io.BytesIO(stream.read())).active
    return [[cell.value for cell in row] for row in sheet.iter_rows()], sheet


def test_the_bom_with_approved_mpns(ada, ben, part):
    old = world.approved_mpn(ada, ben, "OLD-1", status="obsolete")
    world.use_mpn(ada, ben, part, old, restriction="Not for HV")
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "=NEW+1", "Yageo", status="active"))
    propose_mpn(ada, part, world.approved_mpn(ada, ben, "WAIT-1", "Bourns"))
    revision = world.released_board(ada, ben, "Control", "A", {part.kpn: 2, "9999-001": 1})
    download = download_bom(ben, revision)
    assert download.name.startswith("Control A BOM")
    content, sheet = sheet_rows(download)
    assert content[1][0].startswith("Released")
    assert content[4][-4:] == ["Manufacturer 1", "MPN 1", "Manufacturer 2", "MPN 2"]
    note = "OLD-1: obsolete\nOLD-1: Not for HV"
    assert content[5] == [
        *(1, part.kpn, "Resistor", 2, None, note),
        *("Yageo", "=NEW+1", "Vishay", "OLD-1"),
    ]
    assert content[6][1:6] == ["9999-001", None, 1, None, "Unknown number"]
    assert sheet["H6"].data_type == "s"  # not a formula


def test_a_draft_says_so_in_the_file(ada, ben, part):
    download = download_bom(ada, world.new_board(ada, "Control", "A", {part.kpn: 2}))
    content, _ = sheet_rows(download)
    assert content[1][0] == "DRAFT, NOT RELEASED" and content[5][5] == "No approved MPN"
    stop_using(ada, part, reason="Weak")
    content, _ = sheet_rows(download_bom(ada, download.revision))
    assert content[5][5] == "Do not use"


@pytest.mark.parametrize("missing", ["part.view", "product.download"])
def test_the_download_needs_both_privileges(make_user, ada, missing):
    revision = world.new_board(ada, "Control", "A", {"1102-001": 1})
    person = make_user("x", "product.view", *({"part.view", "product.download"} - {missing}))
    with pytest.raises(Denied):
        download_bom(person, revision)


def test_every_download_is_kept_as_it_was(ada, ben, part):
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "FIRST-1"))
    revision = world.new_board(ada, "Control", "A", {part.kpn: 2})
    kept = download_bom(ada, revision)
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben, "SECOND-1"))
    download_bom(ada, revision)
    assert revision.downloads.count() == 2 and kept.by == ada
    rows, _ = sheet_rows(kept)
    assert "FIRST-1" in rows[5] and "SECOND-1" not in rows[5]
    assert events_of_pcb(revision.pcb).latest("at").action == "pcb_revision.bom_downloaded"
    for change in (kept.delete, lambda: BomDownload.objects.update(name="x")):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()


# --- Comparison ------------------------------------------------------------


def test_comparison_with_the_release_before(ada, ben, part, pcb):
    def build(name, bom, files):
        revision = start_revision(ada, pcb, RevisionDetails(name, repository_ref=f"v{name}"))
        text = world.file("KPN,Qty,Reference,Value\n" + bom)
        upload_bom(ada, revision, revision.version, "bom.csv", text)
        for file_name, content in files.items():
            kind = PcbFileKind.FABRICATION if "gerber" in file_name else PcbFileKind.TEST
            add_file(ada, revision, kind, file_name, world.file(content))
        revision.refresh_from_db()
        return revision

    first = build(
        "A",
        f"{part.kpn},2,R1 R2,\n1-2,1,C1,\n1-3,2,L10 L2,\n1-5,2,D1 D2,\n,1,X1,Screw\n",
        {"gerber.zip": "one", "plan.txt": "same", "old.txt": "old"},
    )
    assert compare_pcb(first) is None
    first = world.approve_it(ada, ben, first)
    second = build(
        "B",
        "1-2,3,C1 C2 C3,\n1-3,2,L2 L10,\n1-4,1,L1,\n1-5,2,D2 D3,\n,1,X1,Screw\n",
        {"gerber.zip": "two", "plan.txt": "same"},
    )
    found = compare_pcb(second)
    assert found.base == first
    assert [(r.kpn, r.after, r.references) for r in found.bom.added] == [("1-4", 1, ["L1"])]
    changed = [
        (r.kpn, r.before, r.after, r.new_references, r.old_references) for r in found.bom.changed
    ]
    assert changed == [
        ("1-2", 1, 3, ["C2", "C3"], []),
        ("1-5", Decimal(2), Decimal(2), ["D3"], ["D1"]),
    ]
    (gone,) = found.bom.deleted
    assert (gone.kpn, gone.references, gone.known) == (part.kpn, ["R1", "R2"], True)
    assert gone.description == "Resistor"
    assert found.bom.unchanged == 2  # another order of the references is no change
    assert [(f.before, f.after, f.same_name) for f in found.files] == [
        ("gerber.zip", "gerber.zip", True),
        ("old.txt", None, False),
    ]
    assert found.unchanged_files == 1
    # Afterwards it still shows what this revision changed.
    second = world.approve_it(ada, ben, second)
    third = world.released_board(ada, ben, pcb, "C", {"1-4": 1})
    assert compare_pcb(second).base == first and compare_pcb(third).base == second
    assert compare_pcb(third, first).base == first
