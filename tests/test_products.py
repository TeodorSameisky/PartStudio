import io
import re
from decimal import Decimal
from importlib import import_module

import pytest
from django.apps import apps
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.urls import reverse
from openpyxl import load_workbook
from PIL import Image

from accounts.models import Role
from costs.calculate import lines_of
from files.models import StoredFile
from files.services import open_file
from parts import services as parts
from parts.models import Category, Part, PartRevision
from parts.services import Outdated
from products import health, services
from products.bom_file import BomProblems, read_bom
from products.models import (
    BomDownload,
    BomLine,
    Pcb,
    PcbFile,
    PcbRevision,
    Product,
    ProductPcb,
    Tag,
)
from products.parts_list import used_parts
from products.usage import built_with, directly_in, pcb_history, product_history, usage, where_used
from sources import services as sources
from sources.models import ApprovedSource
from tests.helpers import use

BOM = "Reference,Qty,KPN,Value\n"


@pytest.fixture(autouse=True)
def storage(settings, tmp_path):
    settings.STORAGES = {
        **settings.STORAGES,
        "blobs": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": tmp_path, "allow_overwrite": True},
        },
    }


@pytest.fixture
def ada(make_user):
    return make_user("ada", "part.view", "part.draft", "product.view", "product.edit")


@pytest.fixture
def ben(make_user):
    return make_user("ben", "part.view", "product.view", "product.download", "product.release")


def upload(text, name="bom.csv"):
    return SimpleUploadedFile(name, text.encode() if isinstance(text, str) else text)


@pytest.fixture
def make(ada, ben):
    """A PCB revision with a BOM of KPN to number of pieces."""

    def make(pcb, name, bom, released=True):
        if isinstance(pcb, str):
            pcb = services.create_pcb(ada, name=pcb)
        revision = services.start_pcb_revision(ada, pcb, name=name)
        text = "KPN,Qty\n" + "".join(f"{kpn},{number}\n" for kpn, number in bom.items())
        revision = services.upload_bom(ada, revision, upload(text))
        return services.release(ben, revision, revision.version) if released else revision

    return make


@pytest.fixture
def drive(ada):
    return services.create_product(ada, name="X-HV-20", tags=["HV", " 20  A", "hv"])


# --- Reading BOM files -----------------------------------------------------


def rows(content):
    result = read_bom(content if isinstance(content, bytes) else content.encode())
    return [(r.kpn, r.quantity, r.designators, r.description) for r in result.rows]


def test_kicad_export_is_read():
    text = (
        '"Reference","Value","Qty","DNP","KPN"\n'
        '"R1,R2","10k","2","","1102-001"\n'
        '"C1","100n","1","DNP","1201-001"\n'
        '"H1","Hole","1","","~"\n'
        '"R7","10k","1","","1102-001"\n'
    )
    assert rows(text) == [
        ("1102-001", 3, ["R1", "R2", "R7"], "10k"),
        ("", 1, ["H1"], "Hole"),
    ]
    assert read_bom(text.encode()).not_fitted == 1


@pytest.mark.parametrize(
    "content",
    [
        "KPN;Menge\n1102-001;2\n",
        "\ufeffkpn,quantity\r\n1102-001,2\r\n",
        "Drive X\n\nKPN\tRef Des\n1102-001\tR1 R2\n",
        "KPN;Menge\n1102-001;2\n".encode("utf-16"),
        "Designation;KPN;Quantity\nWiderstand für X;1102-001;2\n".encode("cp1252"),
    ],
)
def test_other_layouts_are_read(content):
    assert [row[:2] for row in rows(content)] == [("1102-001", 2)]


def test_amounts_can_be_fractions():
    assert rows("KPN;Menge\n9001-001;0,5\n")[0][1] == Decimal("0.5")


def test_problems_are_listed_by_row():
    text = BOM + "R1,many,1102-001,\nR2 R3,3,1102-002,\nR4,1,1102-003,\nR4,1,1102-004,\n"
    with pytest.raises(BomProblems) as error:
        read_bom(text.encode())
    problems = error.value.problems
    assert [problem.split(":")[0] for problem in problems] == ["Row 2", "Row 3", "Row 5"]
    assert "R4 is already in row 4" in problems[2]


@pytest.mark.parametrize(
    "content",
    [b"", b"PK\x03\x04\x00\x00", b"MPN,Qty\nX,1\n", b"KPN,Qty\n", b"KPN,Qty\n1,0\n",
     b"KPN,Qty\n1,\n", b'KPN,Qty\n1,"1,000"\n', b"\xff\xfe\x00"],
)  # fmt: skip
def test_unusable_files_are_refused(content):
    with pytest.raises(BomProblems):
        read_bom(content)


def test_ranges_do_not_have_to_match_the_quantity():
    assert rows(BOM + "R1-R4,4,1102-001,\n")[0][1] == 4


# --- Products and tags -----------------------------------------------------


def test_tags_are_reused_whatever_their_case(ada, drive):
    assert sorted(tag.name for tag in drive.tags.all()) == ["20 A", "HV"]
    services.create_product(ada, name="X-HV-40", tags=["hv", "40 A"])
    assert Tag.objects.count() == 3


def test_names_are_unique(ada, drive):
    with pytest.raises(ValidationError):
        services.create_product(ada, name="x-hv-20")


def test_product_changes_are_in_its_history(ada, drive):
    data = {"name": "X-HV-20", "description": ""}
    with pytest.raises(ValidationError, match="why"):
        services.update_product(ada, drive, 1, tags=["HV"], reason=" ", **data)
    services.update_product(ada, drive, 1, tags=["HV"], reason="Wrong range", **data)
    event = product_history(drive)[0]
    assert (event.changes, event.reason) == ([("tags", "", "removed 20 A")], "Wrong range")
    with pytest.raises(Outdated):
        services.update_product(ada, drive, 1, tags=[], reason="x", **data)


def test_a_pcb_is_shared_by_products(ada, make, drive):
    a = make("Control", "A", {"1102-001": 2})
    b = make(a.pcb, "B", {"1102-001": 3})
    other = services.create_product(ada, name="Y")
    use = services.add_pcb(ada, drive, a.pcb, quantity=2)
    services.add_pcb(ada, other, a.pcb)
    assert [use.revision for use in built_with(ProductPcb.objects.all())] == [b, b]
    with pytest.raises(ValidationError, match="already uses"):
        services.add_pcb(ada, drive, a.pcb)
    with pytest.raises(ValidationError, match="no revision"):
        services.add_pcb(ada, drive, services.create_pcb(ada, name="Empty"))
    services.change_use(ada, use, quantity=1, reason="New layout")
    event = product_history(drive)[0]
    assert event.changes == [("quantity", "2", "1")]
    assert event.reason == "Control: New layout"
    services.remove_use(ada, use, reason="Not needed")
    assert not drive.pcbs.exists() and other.pcbs.count() == 1


# --- PCB revisions ---------------------------------------------------------


def test_release_needs_a_bom_and_a_current_view(ada, ben):
    pcb = services.create_pcb(ada, name="Control")
    revision = services.start_pcb_revision(ada, pcb, name="A")
    with pytest.raises(ValidationError, match="BOM"):
        services.release(ben, revision, 1)
    services.upload_bom(ada, revision, upload("KPN,Qty\n1102-001,1\n"))
    with pytest.raises(Outdated):  # ben has not seen the BOM yet
        services.release(ben, revision, 1)
    with pytest.raises(PermissionDenied):
        services.release(ada, revision, 2)
    released = services.release(ben, revision, 2, note="First series")
    assert (released.released_by, released.state) == (ben, "released")
    assert pcb_history(pcb)[0].reason == "First series"


def test_nobody_releases_a_revision_they_worked_on(make_user, ben, settings):
    both = ("part.view", "product.view", "product.edit", "product.release")
    ann, joe, kim = make_user("ann", *both), make_user("joe", *both), make_user("kim", *both)
    revision = services.start_pcb_revision(ann, services.create_pcb(ann, name="Control"), name="A")
    services.upload_bom(joe, revision, upload("KPN,Qty\n1102-001,1\n"))
    item = services.add_file(kim, revision, kind="other", upload=upload("x", "a.txt"))
    services.remove_file(kim, item)
    revision.refresh_from_db()
    assert set(revision.editors.all()) == {ann, joe, kim}
    revision = services.submit_revision(ann, revision, revision.version)
    for person in (ann, joe, kim):
        with pytest.raises(PermissionDenied, match="Someone else"):
            services.release(person, revision, revision.version)
        with pytest.raises(PermissionDenied, match="Someone else"):
            services.return_revision(person, revision, revision.version, note="No")
    assert not services.release(ben, revision, revision.version).is_draft
    settings.ALLOW_SELF_APPROVAL = True
    second = services.start_pcb_revision(ann, revision.pcb, name="B")
    second = services.upload_bom(ann, second, upload("KPN,Qty\n1102-001,1\n"))
    assert services.release(ann, second, second.version).is_released


def test_editors_of_open_revisions_come_from_the_log(ada, ben, make):
    released, draft = make("Control", "A", {"1-1": 1}), make("Power", "A", {"1-1": 1}, False)
    for revision in (released, draft):
        revision.editors.clear()
    import_module("products.migrations.0011_pcb_editors").from_the_log(apps, None)
    assert list(draft.editors.all()) == [ada] and not released.editors.exists()


def test_a_released_revision_is_fixed(ada, make):
    revision = make("Control", "A", {"1102-001": 1})
    data = {"name": "Z", "notes": "", "repository_ref": ""}
    for change in (
        lambda: services.upload_bom(ada, revision, upload("KPN,Qty\n1,1\n")),
        lambda: services.add_file(ada, revision, kind="other", upload=upload("x")),
        lambda: services.update_pcb_revision(ada, revision, revision.version, **data),
    ):
        with pytest.raises(ValidationError, match="released"):
            change()
    stored = StoredFile.objects.first()
    for change in (
        lambda: PcbRevision.objects.update(notes="x"),
        lambda: BomLine.objects.update(quantity=5),
        lambda: BomLine.objects.all().delete(),
        lambda: BomLine.objects.create(revision=revision, kpn="1", quantity=1),
        lambda: PcbFile.objects.create(revision=revision, kind="other", name="x", file=stored),
    ):
        with pytest.raises(DatabaseError, match="finished PCB revision"), transaction.atomic():
            change()


def test_a_bad_bom_keeps_the_old_one(ada, make):
    revision = make("Control", "A", {"1102-001": 1}, released=False)
    with pytest.raises(ValidationError, match="Row 2"):
        services.upload_bom(ada, revision, upload("KPN,Qty\n1102-002,x\n"))
    assert [line.kpn for line in revision.lines.all()] == ["1102-001"]


def test_files_are_stored_once(ada, make):
    first = make("Control", "A", {"1": 1}, released=False)
    second = make("Power", "A", {"1": 1}, released=False)
    before = StoredFile.objects.count()
    item = services.add_file(ada, first, kind="fabrication", upload=upload("same", "gerber.zip"))
    services.add_file(ada, second, kind="fabrication", upload=upload("same", "gerber.zip"))
    assert StoredFile.objects.count() == before + 1
    with pytest.raises(ValidationError, match="already|exists"):
        services.add_file(ada, first, kind="other", upload=upload("new", "GERBER.zip"))
    services.remove_file(ada, item)
    assert not first.files.exists() and second.files.exists()


# --- Where used ------------------------------------------------------------


def test_where_used_reads_every_bom(ada, make, drive):
    a = make("Control", "A", {"1102-001": 2, "1102-002": 1})
    make(a.pcb, "B", {"1102-001": 3})
    make(a.pcb, "C", {"1102-001": 4}, released=False)
    power = make("Power", "A", {"1102-001": 5, "1102-0011": 9})
    services.add_pcb(ada, drive, power.pcb, quantity=2)

    def used(kpn, current=True):
        return [
            (line.revision.pcb.name, line.revision.name, line.amount)
            for line in where_used(kpn)
            if line.current is current
        ]

    assert used("1102-001") == [("Control", "C", "4"), ("Control", "B", "3"), ("Power", "A", "5")]
    assert used("1102-001", current=False) == [("Control", "A", "2")]
    assert used("1102-002") == []
    line = next(line for line in where_used("1102-001") if line.revision == power)
    assert line.products == [(drive, "10")]
    # A product has the PCB in every current revision, and never in a replaced one.
    services.add_pcb(ada, drive, a.pcb)
    amounts = {line.revision.name: line.products for line in where_used("1102-001")[:2]}
    assert amounts == {"C": [(drive, "4")], "B": [(drive, "3")]}
    assert [line.products for line in where_used("1102-002")] == [[]]


def test_a_product_follows_the_newest_release(ada, ben, make, drive):
    a = make("Control", "A", {"1102-001": 1}, released=False)
    services.add_pcb(ada, drive, a.pcb)

    def current():
        return built_with(drive.pcbs.all())[0].revision

    b = make(a.pcb, "B", {"1102-001": 2}, released=False)
    assert current() == b  # never released: the latest draft
    services.release(ben, a, a.version)
    assert current() == a
    services.release(ben, b, b.version)
    assert current() == b


def test_where_used_on_the_pages(client, make_user, ada, make):
    make("Control", "A", {"1102-001": 2})
    category = Category.objects.create(code="1102", name="Resistors")
    part = parts.create_part(ada, category, description="10k")  # entered after the BOM
    assert part.kpn == "1102-001"
    client.force_login(ada)
    for url in ("part_detail", "where_used"):
        assert "Control" in client.get(reverse(url, args=[part.kpn])).content.decode()
    client.force_login(make_user("viewer", "part.view"))
    assert "Where used" not in client.get(reverse("part_detail", args=[part.kpn])).content.decode()
    assert client.get(reverse("where_used", args=[part.kpn])).status_code == 403


def test_discontinued_products_can_be_hidden(client, make_user, ada, make, drive):
    category = Category.objects.create(code="1102", name="Resistors")
    kpn = parts.create_part(ada, category, description="10k").kpn
    shared, old, free = (make(name, "A", {kpn: 1}) for name in ("Shared", "Old", "Free"))
    gone = services.create_product(ada, name="Z-OLD", lifecycle="discontinued")
    for product, revision in ((drive, shared), (gone, shared), (gone, old)):
        services.add_pcb(ada, product, revision.pcb)
    services.add_part(ada, gone, kpn)

    found = usage(kpn)
    assert found["discontinued"] == 1 and found["direct"] == [(gone, "1")]
    assert [line.revision for line in found["used"]] == [free, old, shared]
    found = usage(kpn, hide_discontinued=True)
    assert found["discontinued"] == 1 and found["direct"] == []
    assert [(line.revision, line.products) for line in found["used"]] == [
        (free, []),
        (shared, [(drive, "1")]),
    ]

    client.force_login(ada)
    for name in ("part_detail", "where_used"):
        url = reverse(name, args=[kpn])
        shown = client.get(url).content.decode()
        assert "Z-OLD" in shown and "?discontinued=hide#where-used" in shown
        hidden = client.get(url, {"discontinued": "hide"}).content.decode()
        assert "Z-OLD" not in hidden and "X-HV-20" in hidden and 'aria-current="true"' in hidden
    data = {"name": "X-HV-20", "tags": "", "description": "", "lifecycle": "discontinued"}
    client.post(reverse("product_edit", args=[drive.pk]), {**data, "version": 1, "reason": "EOL"})
    event = product_history(drive)[0]
    assert ("lifecycle", "In development", "Discontinued") in event.changes
    listed = client.get(reverse("product_list"), {"lifecycle": "current"}).content.decode()
    assert "No products match" in listed
    assert "Z-OLD" in client.get(reverse("product_list")).content.decode()


# --- Pages -----------------------------------------------------------------


def test_whole_path_through_the_pages(client, ada, ben):
    client.force_login(ada)
    data = {"name": "X-MV-10", "tags": "MV, 10 A", "description": "Small"}
    data["lifecycle"] = "active"
    product_page = client.post(reverse("product_new"), data)["Location"]
    product = Product.objects.get()

    bad = {"name": "Control", "description": "", "repository_url": "javascript:alert(1)"}
    assert client.post(reverse("pcb_new"), bad).status_code == 200
    good = bad | {"repository_url": "https://git.example.com/control"}
    new_revision = client.post(reverse("pcb_new"), good)["Location"]
    data = {"name": "A", "repository_ref": "v1.0", "notes": "First"}
    page = client.post(new_revision, data)["Location"]
    refused = client.post(page, {"form": "bom", "file": upload(BOM + "R1,x,1102-001,\n")})
    assert "Row 2" in refused.content.decode()
    client.post(page, {"form": "bom", "file": upload(BOM + "R1 R2,2,1102-001,10k\n")})
    gerber = io.BytesIO(b"<script>")
    gerber.name = "gerber.html"
    client.post(page, {"form": "file", "kind": "fabrication", "upload": gerber})
    text = client.get(page).content.decode()
    assert "Unknown number" in text and "gerber.html" in text and "R1, R2" in text
    item = PcbFile.objects.get()
    assert client.get(reverse("file_download", args=[item.pk])).status_code == 403

    revision = PcbRevision.objects.get()
    client.post(product_page, {"pcb": revision.pcb_id, "quantity": 2, "reason": ""})
    text = client.get(product_page).content.decode()
    history = reverse("product_history", args=[product.pk])
    assert "https://git.example.com/control" in text and f'href="{history}"' in text
    assert "PCB added to product" in client.get(history).content.decode()
    use = product.pcbs.get()
    change = reverse("use_action", args=["pcbs", use.pk, "change"])
    client.post(change, {"quantity": 3, "reason": "Three axes"})
    use.refresh_from_db()
    assert use.quantity == 3
    for url in ("product_list", "pcb_list"):
        assert client.get(reverse(url)).status_code == 200
    edit = client.get(reverse("product_edit", args=[product.pk])).content.decode()
    assert 'value="10 A, MV"' in edit

    client.force_login(ben)
    release = reverse("review", args=["pcb", revision.pk])
    client.post(release, {"version": revision.version, "answer": "approve"})
    revision.refresh_from_db()
    assert not revision.is_draft
    sent = client.get(reverse("file_download", args=[item.pk]))
    assert b"".join(sent.streaming_content) == b"<script>"
    assert sent["Content-Type"] == "application/octet-stream"
    assert sent["Content-Disposition"].startswith("attachment")
    assert client.get(reverse("bom_download", args=[revision.pk])).status_code == 200
    for url, pk in (("pcb_detail", revision.pcb_id), ("pcb_history", revision.pcb_id),
                    ("product_history", product.pk)):  # fmt: skip
        assert client.get(reverse(url, args=[pk])).status_code == 200


def test_products_are_filtered_by_all_tags(client, ada, drive):
    services.create_product(ada, name="X-MV-20", tags=["MV", "20 A"])
    services.create_product(ada, name="Y-HV-20", tags=["HV", "20 A", "Servo Y"])
    client.force_login(ada)

    def listed(**query):
        page = client.get(reverse("product_list"), query).content.decode().split("<tbody>")[1]
        return re.findall(r"/products/[^>]*>([^<]+)</a>", page)

    assert listed() == ["X-HV-20", "X-MV-20", "Y-HV-20"]
    assert listed(tag=["HV", "20 A"]) == ["X-HV-20", "Y-HV-20"]
    assert listed(tag=["HV", "Servo Y"]) == ["Y-HV-20"]
    assert listed(q="mv") == ["X-MV-20"]
    assert listed(q="servo") == ["Y-HV-20"]  # a tag
    page = client.get(reverse("product_list"), {"tag": ["HV", "20 A"], "q": "x"}).content.decode()
    assert 'href="?q=x&amp;tag=HV" aria-current="true">20 A' in page


def test_viewers_only_look(client, make_user, make, drive):
    revision = make("Control", "A", {"1": 1}, released=False)
    client.force_login(make_user("viewer", "product.view"))
    assert client.get(reverse("pcb_revision", args=[revision.pk])).status_code == 200
    assert client.get(reverse("product_detail", args=[drive.pk])).status_code == 200
    for url, args in (("product_new", []), ("pcb_new", []), ("pcb_edit", [revision.pcb_id]),
                      ("product_edit", [drive.pk]), ("bom_download", [revision.pk])):  # fmt: skip
        assert client.get(reverse(url, args=args)).status_code == 403
    data = {"form": "bom", "file": upload("KPN,Qty\n1,1\n")}
    assert client.post(reverse("pcb_revision", args=[revision.pk]), data).status_code == 403
    client.force_login(make_user("nobody"))
    assert client.get(reverse("product_list")).status_code == 403


def test_starting_roles_can_use_products(db):
    names = {r.name for r in Role.objects.filter(granted__privilege="product.view")}
    assert names == {"Viewer", "Engineer", "Librarian", "Approver", "Administrator"}


# --- Enhanced BOM


def sheet_rows(answer):
    """Of a download page, or of a kept download."""
    content = answer.streaming_content if hasattr(answer, "status_code") else open_file(answer.file)
    sheet = load_workbook(io.BytesIO(b"".join(content))).active
    return [[cell.value for cell in row] for row in sheet.iter_rows()], sheet


def test_the_bom_is_enhanced_with_approved_mpns(
    client, make_user, make, approved_part, approve_mpn
):
    approve_mpn(approved_part, "OLD-1", status="obsolete")
    approve_mpn(approved_part, "=NEW+1", maker="Yageo")
    waiting = sources.create_mpn(
        make_user("eve", "source.draft"), manufacturer="Bourns", mpn="WAIT-1", confirmed=True
    )
    ApprovedSource.objects.create(
        part=approved_part, manufacturer_part=waiting, proposed_by=waiting.created_by
    )
    ApprovedSource.objects.filter(manufacturer_part__mpn="OLD-1").update(restriction="Not for HV")
    revision = make("Control", "A", {approved_part.kpn: 2, "9999-001": 1})
    client.force_login(make_user("viewer", "part.view", "product.view", "product.download"))

    page = client.get(reverse("pcb_revision", args=[revision.pk])).content.decode()
    assert page.index("=NEW+1") < page.index("OLD-1")
    assert "WAIT-1" not in page and "Unknown number" in page

    answer = client.post(reverse("bom_with_mpns", args=[revision.pk]))
    assert "Control A BOM" in answer["Content-Disposition"]
    content, sheet = sheet_rows(answer)
    assert content[1][0].startswith("Released")
    assert content[4][-4:] == ["Manufacturer 1", "MPN 1", "Manufacturer 2", "MPN 2"]
    assert content[5] == [
        1, approved_part.kpn, "Resistor", 2, None, "OLD-1: obsolete\nOLD-1: Not for HV",
        "Yageo", "=NEW+1", "Vishay", "OLD-1",
    ]  # fmt: skip
    assert content[6][1:6] == ["9999-001", None, 1, None, "Unknown number"]
    assert sheet["H6"].data_type == "s"  # not a formula


def test_parts_without_an_approved_mpn_are_marked(client, make_user, make, approved_part):
    revision = make("Control", "A", {approved_part.kpn: 2}, released=False)
    client.force_login(make_user("viewer", "part.view", "product.view", "product.download"))
    page = client.get(reverse("pcb_revision", args=[revision.pk])).content.decode()
    assert "No approved MPN 1" in page
    content, _ = sheet_rows(client.post(reverse("bom_with_mpns", args=[revision.pk])))
    assert content[1][0] == "DRAFT, NOT RELEASED" and content[5][5] == "No approved MPN"


@pytest.mark.parametrize("missing", ["part.view", "product.download"])
def test_the_enhanced_bom_needs_both_privileges(client, make_user, make, missing):
    revision = make("Control", "A", {"1102-001": 1})
    client.force_login(
        make_user("viewer", "product.view", *({"part.view", "product.download"} - {missing}))
    )
    url = reverse("bom_with_mpns", args=[revision.pk])
    assert url not in client.get(reverse("pcb_revision", args=[revision.pk])).content.decode()
    assert client.post(url).status_code == 403


def test_every_enhanced_bom_is_kept_as_it_was(client, make_user, make, approved_part, approve_mpn):
    approve_mpn(approved_part, "FIRST-1")
    revision = make("Control", "A", {approved_part.kpn: 2})
    client.force_login(make_user("viewer", "part.view", "product.view", "product.download"))
    page, url = (reverse(name, args=[revision.pk]) for name in ("pcb_revision", "bom_with_mpns"))
    assert client.get(url).status_code == 405 and not BomDownload.objects.exists()
    sent = b"".join(client.post(url).streaming_content)
    approve_mpn(approved_part, "SECOND-1")
    client.post(url)
    kept = BomDownload.objects.last()
    assert kept.by.username == "viewer" and revision.downloads.count() == 2
    again = client.get(reverse("kept_bom", args=[kept.pk]))
    assert b"".join(again.streaming_content) == sent
    rows, _ = sheet_rows(client.get(reverse("kept_bom", args=[kept.pk])))
    assert "FIRST-1" in rows[5] and "SECOND-1" not in rows[5]
    assert "2 times" in client.get(page).content.decode()
    assert pcb_history(revision.pcb)[0].action == "pcb.bom_downloaded"
    for change in (kept.delete, lambda: BomDownload.objects.update(name="x")):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    client.force_login(make_user("other", "product.view", "product.download"))
    assert client.get(reverse("kept_bom", args=[kept.pk])).status_code == 403
    assert "2 times" not in client.get(page).content.decode()


def test_discarding_a_pcb_draft(client, ada, ben, make, drive):
    revision = make("Control", "A", {"1102-001": 1}, released=False)
    pcb = revision.pcb
    use = services.add_pcb(ada, drive, pcb)
    with pytest.raises(PermissionDenied):
        services.discard_revision(ben, revision, revision.version, note="Wrong")
    with pytest.raises(ValidationError, match="Say why"):
        services.discard_revision(ada, revision, revision.version, note=" ")
    with pytest.raises(ValidationError, match="product uses this PCB"):
        services.discard_revision(ada, revision, revision.version, note="Wrong")
    services.remove_use(ada, use, reason="Wrong")
    client.force_login(ada)
    url = reverse("review_discard", args=["pcb", revision.pk])
    answer = client.post(url, {"version": revision.version, "note": "Wrong"})
    assert answer["Location"] == reverse("pcb_detail", args=[pcb.pk])
    revision.refresh_from_db()
    assert revision.is_discarded and where_used("1102-001") == []
    assert reverse("pcb_revision", args=[revision.pk]) not in client.get(answer["Location"]).text
    assert "Discarded" in client.get(reverse("pcb_revision", args=[revision.pk])).text
    with pytest.raises(ValidationError, match="no revision yet"):
        services.add_pcb(ada, drive, pcb)
    with pytest.raises(ValidationError, match="discarded"):
        services.upload_bom(ada, revision, upload("KPN,Qty\n1102-001,1\n"))
    with pytest.raises(DatabaseError), transaction.atomic():
        PcbRevision.objects.filter(pk=revision.pk).update(state="draft")
    with pytest.raises(DatabaseError), transaction.atomic():
        revision.lines.all().delete()
    second = make(pcb, "A", {"1102-001": 1})  # the name is free again
    services.add_pcb(ada, drive, pcb)
    assert built_with(drive.pcbs.all())[0].revision == second
    with pytest.raises(Outdated):
        services.discard_revision(ada, second, second.version, note="Too late")


def test_parts_that_should_not_be_used(client, ada, make, drive, approved_part, make_user):
    kpn, other = approved_part.kpn, parts.create_part(ada, approved_part.category, description="N")
    revision = make("Control", "A", {kpn: 2})
    with pytest.raises(ValidationError, match="not approved yet"):
        parts.stop_using(ada, approved_part, reason="Too weak", replaced_by=other.kpn)
    for wrong, text in ((kpn, "itself"), ("9999-999", "no part")):
        with pytest.raises(ValidationError, match=text):
            parts.stop_using(ada, approved_part, reason="Too weak", replaced_by=wrong)
    draft = other.revisions.get()
    PartRevision.objects.filter(pk=draft.pk).update(state="approved")
    Part.objects.filter(pk=other.pk).update(current=draft)
    client.force_login(ada)
    found = client.get(reverse("replacement_suggestions", args=[kpn]), {"q": "1102"}).text
    assert other.kpn in found and kpn not in found
    sent = {"reason": "Too weak", "replaced_by": other.kpn}
    client.post(reverse("part_use", args=[kpn]), sent)
    approved_part.refresh_from_db()
    assert approved_part.warning == f"Do not use, replaced by {other.kpn}"
    with pytest.raises(ValidationError, match="itself marked"):  # so there is never a circle
        parts.stop_using(ada, other, reason="Loop", replaced_by=kpn)

    page = client.get(reverse("part_detail", args=[kpn])).text
    assert "Too weak" in page and "Use again" in page
    assert f">{kpn}</a>" in client.get(reverse("part_detail", args=[other.kpn])).text
    listed = client.get(reverse("part_list"), {"status": "do_not_use"}).text
    assert f">{kpn}</a>" in listed and f">{other.kpn}</a>" not in listed
    page = client.get(reverse("pcb_revision", args=[revision.pk])).text
    assert "Do not use 1" in page and "Replaced by" in page
    risks = health.bom_health([(revision, 1)]).problem_lines[0].problems
    assert risks[0].text == approved_part.warning
    loader = make_user("loader", "part.view", "product.download")
    rows, _ = sheet_rows(services.download_bom(loader, revision))
    assert rows[5][5] == approved_part.warning
    assert kpn not in client.get(reverse("part_suggestions", args=[drive.pk]), {"q": kpn}).text
    with pytest.raises(ValidationError, match="Do not use"):
        services.add_part(ada, drive, kpn)

    client.post(reverse("part_use", args=[kpn]), {"reason": "Mistake", "again": "1"})
    approved_part.refresh_from_db()
    assert (approved_part.warning, approved_part.replaced_by) == ("", None)


# --- Health


@pytest.fixture
def approved_part(make_user, ada):
    category = Category.objects.create(code="1102", name="Resistors")
    part = parts.create_part(ada, category, description="Resistor")
    author = make_user("author", "part.submit")
    draft = part.revisions.get()
    revision = parts.submit(author, draft, draft.version)
    parts.approve(make_user("boss", "part.approve"), revision, revision.version)
    part.refresh_from_db()
    return part


@pytest.fixture
def approve_mpn(make_user):
    """An approved MPN for a part, with a status and RoHS value."""
    actor = make_user("sue", "part.view", "part.approve", "source.draft", "source.approve")
    other = make_user("tom", "source.approve")

    def approve_mpn(part, number, maker="Vishay", status="active", rohs="compliant"):
        item = sources.create_mpn(actor, manufacturer=maker, mpn=number, rohs=rohs, confirmed=True)
        if status:
            sources.set_status(actor, item, status=status, source="Website")
        use(actor, other, part, item)

    return approve_mpn


def found(revision, kpn):
    line = next(item for item in health.bom_health([(revision, 1)]).lines if item.kpn == kpn)
    return [(problem.check, problem.level) for problem in line.problems]


@pytest.mark.parametrize(
    ("mpns", "problems"),
    [
        ([], [("mpn", "bad")]),
        ([{}], [("source", "wait")]),
        ([{}, {"maker": "Yageo"}], []),
        ([{}, {}], [("source", "wait")]),  # one manufacturer
        ([{"status": "obsolete"}], [("lifecycle", "bad")]),
        ([{"status": "obsolete"}, {"status": "nrnd", "maker": "Yageo"}],
         [("lifecycle", "bad"), ("source", "wait")]),
        ([{}, {"status": "obsolete", "maker": "Yageo"}],
         [("lifecycle", "wait"), ("source", "wait")]),
        ([{"rohs": "not_compliant"}, {"rohs": "unknown", "maker": "Yageo"}],
         [("rohs", "bad"), ("rohs", "wait")]),
        ([{"rohs": "exemption"}, {"maker": "Yageo"}], [("rohs", "wait")]),
        ([{"status": ""}, {"maker": "Yageo"}], [("checked", "wait")]),
    ],
)  # fmt: skip
def test_health_of_a_part(make, approved_part, approve_mpn, mpns, problems):
    for number, fields in enumerate(mpns):
        approve_mpn(approved_part, f"M{number}", **fields)
    assert found(make("Control", "A", {approved_part.kpn: 1}), approved_part.kpn) == problems


def test_health_lists_the_worst_first(client, make, ada, approved_part, approve_mpn):
    approve_mpn(approved_part, "M1")
    draft = parts.create_part(ada, approved_part.category, description="Draft")
    bom = {approved_part.kpn: 1, draft.kpn: 1, "9001-001": 1}
    revision = make("Control", "A", bom)
    result = health.bom_health([(revision, 1)])
    assert [line.kpn for line in result.lines] == [draft.kpn, "9001-001", approved_part.kpn]
    checks = {check.code: (check.bad, check.warn, check.unknown) for check in result.checks}
    assert checks["number"] == (2, 0, 0) and checks["mpn"] == (1, 0, 0)
    assert checks["source"] == (0, 1, 2) and checks["rohs"] == (0, 0, 2)

    client.force_login(ada)
    url = reverse("pcb_health", args=[revision.pk])
    assert "3 of 3 parts need attention" in client.get(url).content.decode()
    only = client.get(url, {"check": "source"}).content.decode()
    assert "Single source" in only and "Unknown part number" not in only
    product = services.create_product(ada, name="X-10")
    page = reverse("product_health", args=[product.pk])
    assert "no BOM to check" in client.get(page).content.decode()
    services.add_pcb(ada, product, revision.pcb)
    assert "Single source" in client.get(page).content.decode()


# --- Pictures --------------------------------------------------------------


def drawing(size=(1600, 800), kind="JPEG"):
    stream = io.BytesIO()
    Image.new("RGB", size, "teal").save(stream, kind)
    return SimpleUploadedFile("drive.jpg", stream.getvalue())


def test_product_picture_on_the_pages(client, make_user, ada, drive):
    client.force_login(ada)
    edit = reverse("product_edit", args=[drive.pk])
    assert "Remove picture" not in client.get(edit).content.decode()

    def save(**extra):
        drive.refresh_from_db()
        data = {
            "lifecycle": drive.lifecycle,
            "name": drive.name,
            "tags": "HV, 20 A",
            "reason": "Why",
        }
        page = client.post(edit, {**data, "version": drive.version, **extra}, follow=True)
        drive.refresh_from_db()
        return page.content.decode()

    page = save(picture=drawing())
    links = [reverse(name, args=[drive.pk, drive.picture_key])
             for name in ("product_picture", "product_thumbnail")]  # fmt: skip
    assert links[0] in page and links[1] in client.get(reverse("product_list")).content.decode()
    for link, size in zip(links, [(1200, 600), (160, 80)], strict=True):
        with Image.open(io.BytesIO(client.get(link).content)) as image:
            assert (image.format, image.size) == ("WEBP", size)
    save(picture=drawing())  # the same again
    assert "Choose a JPEG, PNG or WebP" in save(picture=SimpleUploadedFile("a.svg", b"<svg/>"))
    save()  # other edits keep it
    assert drive.picture_key and "Remove picture" in client.get(edit).content.decode()
    client.force_login(make_user("nobody"))
    assert client.get(links[0]).status_code == 403
    client.force_login(ada)
    save(remove_picture="on")
    assert not drive.picture_key and client.get(links[0]).status_code == 404
    events = [(event.action, event.reason) for event in product_history(drive)]
    assert events == [
        ("product.picture_removed", "Why"),
        ("product.picture_set", "Why"),
        ("product.created", ""),
    ]


def test_a_product_is_not_created_with_a_bad_picture(client, ada, drive):
    client.force_login(ada)
    data = {"name": "New", "lifecycle": "development"}
    bad = SimpleUploadedFile("a.jpg", b"nothing")
    client.post(reverse("product_new"), {**data, "picture": bad})
    assert not Product.objects.filter(name="New").exists()
    client.post(reverse("product_new"), {**data, "picture": drawing((50, 90), "PNG")})
    assert Product.objects.get(name="New").picture_key


def test_pcb_picture_on_the_pages(client, make_user, ada):
    client.force_login(ada)
    page = client.post(reverse("pcb_new"), {"name": "Control", "picture": drawing()}, follow=True)
    assert page.status_code == 200
    pcb = Pcb.objects.get()
    links = [reverse(name, args=[pcb.pk, pcb.picture_key])
             for name in ("pcb_picture", "pcb_thumbnail")]  # fmt: skip
    assert links[0] in client.get(reverse("pcb_detail", args=[pcb.pk])).content.decode()
    assert links[1] in client.get(reverse("pcb_list")).content.decode()
    for link, size in zip(links, [(1200, 600), (160, 80)], strict=True):
        with Image.open(io.BytesIO(client.get(link).content)) as image:
            assert (image.format, image.size) == ("WEBP", size)
    client.force_login(make_user("nobody"))
    assert client.get(links[0]).status_code == 403

    client.force_login(ada)
    edit = reverse("pcb_edit", args=[pcb.pk])
    data = {"name": "Control", "reason": "Why", "version": 1}
    bad = SimpleUploadedFile("a.svg", b"<svg/>")
    assert "Choose a JPEG" in client.post(edit, {**data, "picture": bad}).content.decode()
    client.post(edit, {**data, "remove_picture": "on"})
    pcb.refresh_from_db()
    assert not pcb.picture_key and client.get(links[0]).status_code == 404
    assert [(event.action, event.reason) for event in pcb_history(pcb)] == [
        ("pcb.picture_removed", "Why"),
        ("pcb.picture_set", ""),
        ("pcb.created", ""),
    ]


# --- Parts that are not on a PCB -------------------------------------------


def test_parts_without_a_pcb_count_everywhere(client, make_user, ada, make, drive):
    category = Category.objects.create(code="5001", name="Heatsinks")
    sink = parts.create_part(ada, category, description="Heatsink 40 mm")
    services.add_pcb(ada, drive, make("Control", "A", {sink.kpn: 1}).pcb, quantity=2)
    client.force_login(ada)
    found = client.get(reverse("part_suggestions", args=[drive.pk]), {"q": "heat"})
    assert f'data-value="{sink.kpn}"' in found.content.decode()

    def add(**data):
        url = reverse("product_part_new", args=[drive.pk])
        return client.post(url, {"quantity": 1, **data}, follow=True).content.decode()

    assert "There is no part 9" in add(kpn="9")
    assert "quantity above 0" in add(kpn=sink.kpn, quantity=0)
    assert "Heatsink 40 mm" in add(kpn=f" {sink.kpn} ", quantity="1.5")
    assert "already contains" in add(kpn=sink.kpn)

    assert directly_in(sink.kpn) == [(drive, "1.5")]
    row = used_parts([drive]).rows[0]
    assert (row.kpn, dict(row.quantities)[drive]) == (sink.kpn, Decimal("3.5"))  # 2 on PCBs
    uses = drive.parts.all()
    assert [line.quantity for line in lines_of([], uses)] == [Decimal("1.5")]
    assert health.bom_health([], uses).lines[0].problems[0].text == "Part is not approved"
    for url in ("part_detail", "where_used"):
        assert "Not on a PCB" in client.get(reverse(url, args=[sink.kpn])).content.decode()
    page = client.get(reverse("product_health", args=[drive.pk])).content.decode()
    assert sink.kpn in page

    use = drive.parts.get()
    client.post(reverse("use_action", args=["parts", use.pk, "change"]),
                {"quantity": 2, "reason": "Two sides"})  # fmt: skip
    event = product_history(drive)[0]
    assert (event.changes, event.reason) == ([("quantity", "1.5", "2")], f"{sink.kpn}: Two sides")
    client.post(reverse("use_action", args=["parts", use.pk, "remove"]), {"reason": "Not needed"})
    assert not drive.parts.exists()

    client.force_login(make_user("viewer", "product.view", "part.view"))
    assert client.get(reverse("product_detail", args=[drive.pk])).status_code == 200
    url = reverse("product_part_new", args=[drive.pk])
    assert client.post(url, {"kpn": sink.kpn, "quantity": 1}).status_code == 403


def test_a_product_can_have_no_pcb(client, make_user, ada, drive):
    category = Category.objects.create(code="5002", name="Enclosures")
    box = parts.create_part(ada, category, description="Enclosure")
    services.add_part(ada, drive, box.kpn)
    client.force_login(make_user("buyer", "product.view", "cost.view"))
    page = client.get(reverse("product_cost", args=[drive.pk])).content.decode()
    assert box.kpn in page and "Really paid" not in page


# --- One search


def test_a_clear_match_opens_at_once(client, ada, drive, approved_part, approve_mpn):
    approve_mpn(approved_part, "CRCW-0603")
    client.force_login(ada)

    def opened(text):
        return client.get(reverse("search"), {"q": text}).get("Location")

    services.create_pcb(ada, name="X-HV")
    assert opened(approved_part.kpn) == reverse("part_detail", args=[approved_part.kpn])
    assert "/mpns/" in opened("crcw 0603")  # however it is written
    assert opened("x-hv-20") == reverse("product_detail", args=[drive.pk])
    assert "/pcbs/" in opened("X-HV")  # the exact name wins over X-HV-20
    assert opened("X-H") is None and opened("") is None


def test_search_shows_only_what_the_user_may_see(client, make_user, drive, approved_part):
    services.create_pcb(make_user("eve", "product.edit"), name="Resistor board")
    for name in ("search", "search_suggestions"):
        client.force_login(make_user(f"all-{name}", "part.view", "product.view"))
        page = client.get(reverse(name), {"q": "resis"}).content.decode()
        assert approved_part.kpn in page and "Resistor board" in page
        client.force_login(make_user(f"parts-{name}", "part.view"))
        page = client.get(reverse(name), {"q": "resis"}, follow=True).content.decode()
        assert approved_part.kpn in page and "Resistor board" not in page
        client.force_login(make_user(f"nobody-{name}"))
        page = client.get(reverse(name), {"q": "resis"}).content.decode()
        assert approved_part.kpn not in page and "Resistor board" not in page


# --- Long BOMs and risks


def test_a_bom_can_be_reduced_to_its_problems(client, ada, make, approved_part, approve_mpn):
    approve_mpn(approved_part, "OLD-1", status="obsolete")
    revision = make("Control", "A", {approved_part.kpn: 1, "9999-001": 1, "9999-002": 1})
    client.force_login(ada)
    url = reverse("pcb_revision", args=[revision.pk])

    def shown(**query):
        table = client.get(url, query).content.decode().split("<tbody>")[-1]
        return [k for k in (approved_part.kpn, "9999-001", "9999-002") if k in table]

    page = client.get(url).content.decode()
    assert "Unknown number 2" in page and "Every MPN is obsolete 1" in page
    assert shown() == [approved_part.kpn, "9999-001", "9999-002"]
    assert shown(problem="Unknown number") == ["9999-001", "9999-002"]
    assert shown(problem="Every MPN is obsolete") == [approved_part.kpn]
    assert len(shown(problem="something else")) == 3


def test_sustaining_names_the_products(
    client, ada, make_user, make, drive, approved_part, approve_mpn
):
    revision = make("Control", "A", {approved_part.kpn: 1})
    services.add_pcb(ada, drive, revision.pcb, quantity=1)
    client.force_login(ada)
    page = client.get(reverse("sustaining")).content.decode().split("<main")[1]
    assert "Parts without an approved MPN" in page and drive.name in page
    approve_mpn(approved_part, "OLD-1", status="obsolete")
    page = client.get(reverse("sustaining")).content.decode().split("<main")[1]
    assert "Parts without an approved MPN" not in page and drive.name in page
    client.force_login(make_user("parts-only", "part.view"))
    page = client.get(reverse("sustaining")).content.decode().split("<main")[1]
    assert approved_part.kpn in page and drive.name not in page


def test_the_bom_comparison_links_parts(client, ada, make, approved_part):
    first = make("Control", "A", {approved_part.kpn: 1, "9999-001": 1})
    second = make(first.pcb, "B", {"9999-002": 1}, released=False)
    client.force_login(ada)
    url = reverse("review", args=["pcb", second.pk])
    page = client.get(url).content.decode().split("<main")[1]
    assert reverse("part_detail", args=[approved_part.kpn]) in page and "Resistor" in page
    assert "/parts/9999" not in page
