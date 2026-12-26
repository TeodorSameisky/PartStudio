"""What AI clients can prepare. Nothing of it may count before a person has approved it."""

from typing import Any

import pytest

from partstudio.core.errors import Denied
from partstudio.domain.cad.models import CadRevision, LibraryItem
from partstudio.domain.manufacturers.models import Manufacturer, ManufacturerPart
from partstudio.domain.parts.models import MpnUse, Part, PartRevision
from partstudio.domain.parts.numbering import save_organisation
from partstudio.domain.parts.parameters import save_parameter
from partstudio.domain.products.models import Pcb, PcbRevision
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.identity.models import RoleAssignment
from partstudio.platform.reviews import workflow
from partstudio.platform.reviews.models import Entry
from partstudio.platform.reviews.steps import approve, discard, submit
from partstudio.platform.reviews.workflow import clients_of, is_own_work
from tests import cad_files as kicad
from tests import world
from tests.interfaces.mcp.conftest import Client
from tests.oauth_client import HERE

SYMBOL = kicad.library(kicad.symbol("R")).decode()
FOOTPRINT = kicad.footprint("R_0603").decode()


@pytest.fixture
def values(boss, resistors) -> None:
    """A resistor needs a resistance, and can have a power and a package."""
    save_parameter(boss, resistors, name="Resistance", kind="number", unit="Ω", required=True)
    save_parameter(boss, resistors, name="Power", kind="number", unit="W")
    save_parameter(boss, resistors, name="Package", kind="choice", choices=["0402", "0603"])


def part_of(ai: Client, kpn: str = "1102-001") -> dict[str, Any]:
    return ai.use("get_part", kpn=kpn)


# --- The whole way ---------------------------------------------------------


def test_a_new_part_from_nothing_to_its_approval(ada, ben, values, ai) -> None:
    """The client prepares, its person sends, and somebody else approves."""
    made = ai.use(
        "create_part",
        category="resistors",
        description="Resistor 10k",
        values={"resistance": "10k"},
        notes="From the datasheet",
    )
    part, revision = Part.objects.get(), PartRevision.objects.get()
    page = f"{HERE}/reviews/part_revision/{revision.pk}"
    assert made["done"] == "1102-001 was created." and made["check_and_send"] == page
    assert made["state"].startswith("Draft: the user has to check it")
    assert made["part"]["values"] == {"Resistance": "10 kΩ"}
    assert made["part"]["required_values_missing"] == []
    assert made["part"]["still_without"] == ["MPN", "symbol", "footprint"]
    assert part.current is None and part.created_by == ada

    mpn = {"manufacturer": "Vishay", "mpn": "CRCW060310K0FKEA"}
    assert "new manufacturer" in ai.refused("create_mpn", **mpn)
    entered = ai.use(
        "create_mpn", **mpn, status="active", status_source="vishay.com", confirmed=True
    )
    assert entered["mpn"]["status"] == "Active" and entered["state"].startswith("Draft")
    proposed = ai.use("propose_mpn", kpn="1102-001", **mpn, reason="All values fit")
    assert proposed["check_and_send"] == page  # both are sent with the part
    assert proposed["part"]["still_without"] == ["symbol", "footprint"]

    drawn = ai.use(
        "upload_cad_data",
        kpn="1102-001",
        edit_version=proposed["part"]["cad_data"]["edit_version"],
        symbol=SYMBOL,
        footprint=FOOTPRINT,
        reason="Drawn from the datasheet",
    )
    assert drawn["check_and_send"] == page and drawn["cad_data"]["in_kicad"] is None
    change = drawn["cad_data"]["open_change"]
    assert (change["symbol"], change["footprint"], change["errors"]) == ("R", "R_0603", [])
    assert change["reason"] == "Drawn from the datasheet"
    assert part_of(ai)["still_without"] == []

    kinds = (PartRevision, MpnUse, CadRevision, ManufacturerPart)
    assert not any(kind.objects.filter(state="approved").exists() for kind in kinds)
    assert is_own_work(ada, revision)  # so she cannot approve what her client wrote
    revision.refresh_from_db()
    revision = submit(ada, revision, revision.version)
    with pytest.raises(Denied, match="Approve the MPN itself first"):
        approve(ben, revision, revision.version)
    item = ManufacturerPart.objects.get()  # it was sent with the part
    approve(ben, item, item.version)
    approve(ben, revision, revision.version)
    assert [kind.objects.get().state for kind in kinds] == ["approved"] * 4
    (known,) = ai.use("search_parts", in_kicad=True)["rows"]
    assert known["kpn"] == "1102-001"


def test_everybody_sees_that_a_client_wrote_it(ada, ben, values, ai) -> None:
    ai.use("create_part", category="1102", description="Resistor", values={"Resistance": "1k"})
    revision = PartRevision.objects.get()
    assert clients_of(revision) == ["Test client"]
    assert AuditEvent.objects.get(action="part.created").via == "Test client"
    world.approve_it(ada, ben, revision)
    assert AuditEvent.objects.get(action="part_revision.approved").via == ""
    assert set(Entry.objects.values_list("via", flat=True)) == {""}

    item = world.approved_mpn(ada, ben, "NEW-1")
    assert clients_of(item) == []
    ai.use("propose_mpn", kpn="1102-001", manufacturer="Vishay", mpn="NEW-1", reason="It fits")
    said = Entry.objects.get(text="It fits")
    assert (said.author, said.via) == (ada, "Test client")


# --- Parts -----------------------------------------------------------------


def test_an_approved_part_stays_as_it_is(ada, part, values, ai) -> None:
    known = part_of(ai)
    assert known["newer_revision"] is None and known["required_values_missing"] == ["Resistance"]
    change = {"kpn": "1102-001", "edit_version": known["edit_version"], "values": {"Power": "0.1"}}
    assert "Say why the part needs a new revision." in ai.refused("change_part", **change)
    done = ai.use("change_part", **change, reason="Power added")
    assert done["done"] == "Revision 2 of 1102-001 was changed."
    now = done["part"]
    assert (now["state"], now["values"], now["description"]) == ("Approved", {}, "Resistor")
    newer = now["newer_revision"]
    assert (newer["revision"], newer["state"], newer["reason"]) == (2, "Draft", "Power added")
    assert newer["values"] == {"Power": "100 mW"} and newer["description"] == "Resistor"

    # The draft itself needs no new reason, and what is left out stays.
    more = ai.use(
        "change_part",
        kpn="1102-001",
        edit_version=now["edit_version"],
        description="Resistor 0603",
        notes="Thick film",
        values={"Resistance": "4k7"},
    )["part"]["newer_revision"]
    assert more["values"] == {"Resistance": "4.7 kΩ", "Power": "100 mW"}
    assert (more["reason"], more["notes"]) == ("Power added", "Thick film")
    assert Part.objects.get().shown.number == 1


def test_the_answer_says_what_keeps_the_user_from_sending(values, ai) -> None:
    made = ai.use("create_part", category="1102", description="Resistor")
    assert made["state"] == (
        "Draft: the user cannot send it for approval yet. Fill in first: Resistance."
    )
    made = ai.use(
        "upload_cad_data",
        kpn="1102-001",
        edit_version="none",
        symbol=kicad.library(kicad.symbol("Header", ("1", "2", "3"))).decode(),
        footprint=FOOTPRINT,
    )
    assert made["done"] == "The CAD data of 1102-001 was saved."
    assert made["state"].endswith("Resistance. The footprint has no pad for pin 3.")


def test_only_what_was_read_can_be_changed(ada, part, values, ai) -> None:
    before = part_of(ai)["edit_version"]
    draft = world.change(ada, part, description="Changed by a person")
    text = ai.refused("change_part", kpn="1102-001", edit_version=before, description="x")
    assert text.startswith("This is not the current edit_version.")
    now = part_of(ai)["edit_version"]
    ai.use("change_part", kpn="1102-001", edit_version=now, values={"Resistance": "1k"})
    draft.refresh_from_db()
    submit(ada, draft, draft.version)
    waiting = part_of(ai)["edit_version"]
    text = ai.refused("change_part", kpn="1102-001", edit_version=waiting, description="x")
    assert text == "This is waiting for approval. Take it back to change it."


@pytest.mark.parametrize(
    ("arguments", "says"),
    [
        ({"category": "x"}, "There is no category “x”. Call list_categories."),
        ({"values": {"Pins": "2"}}, "no parameter “Pins”. Possible: Resistance, Power, Package."),
        ({"values": {"Resistance": "many"}}, "Resistance: "),
        ({"values": {"Resistance": "1k", "Power": "x"}}, "Power: "),
        ({"values": {"Package": "603"}}, "Package: Choose one of these: 0402, 0603."),
        ({"kpn": "1102-500"}, "You need the privilege"),
        ({"organisation": "x"}, "There is no organisation “x”. Possible: Main."),
        ({"description": ""}, "description: String should have at least 1 character"),
        ({"notes": "\0"}, "a character that cannot be used"),
    ],
)
def test_a_part_that_cannot_be_created(values, ai, arguments, says) -> None:
    wanted = {"category": "1102", "description": "Resistor", **arguments}
    assert says in ai.refused("create_part", **wanted)
    assert not Part.objects.exists()


def test_a_part_that_probably_exists(ada, draft_part, ai) -> None:
    wanted = {"category": "1102", "description": "resistor "}
    text = ai.refused("create_part", **wanted)
    assert "1102-001 has exactly this description." in text and "confirmed: true" in text
    assert ai.use("create_part", **wanted, confirmed=True)["part"]["kpn"] == "1102-002"


def test_a_discarded_part_does_not_count(ada, draft_part, ai) -> None:
    discard(ada, draft_part.shown, 1, text="Not needed")
    assert ai.use("search_parts")["total"] == 0
    assert [one["parts"] for one in ai.use("list_categories")["rows"]] == [0]
    (row,) = ai.use("search_parts", query="1102-001")["rows"]
    assert row["discarded"] and part_of(ai)["state"] == "Discarded"
    made = ai.use("create_part", category="1102", description="Resistor")
    assert made["part"]["kpn"] == "1102-002"


def test_a_part_of_one_of_several_organisations(boss, resistors, ai) -> None:
    save_organisation(boss, name="Older", takes_existing=True)
    wanted = {"category": "1102", "description": "Resistor"}
    assert "Possible: Main, Older." in ai.refused("create_part", **wanted)
    ai.refused("create_part", **wanted, organisation="older")  # it needs the number
    made = ai.use("create_part", **wanted, organisation="older", kpn="R 10k/1%")
    assert made["part"]["kpn"] == "R 10k/1%"


# --- MPNs ------------------------------------------------------------------


def test_an_mpn_is_corrected_until_it_is_approved(ada, ben, ai) -> None:
    made = ai.use("create_mpn", manufacturer="Vishy", mpn="CRCW 0603", confirmed=True)["mpn"]
    known = {"manufacturer": "vishy", "mpn": "crcw0603"}
    assert "Nothing was changed." in ai.refused(
        "change_mpn", **known, edit_version=made["edit_version"]
    )
    wrong = ai.refused("change_mpn", **known, edit_version=made["edit_version"], datasheet="x")
    assert "datasheet: Enter a valid URL" in wrong
    changed = ai.use(
        "change_mpn",
        **known,
        edit_version=made["edit_version"],
        new_manufacturer="Vishay",
        new_mpn="CRCW0603",
        rohs="compliant",
        datasheet="https://example.com/a.pdf",
        confirmed=True,
    )["mpn"]
    assert (changed["manufacturer"], changed["mpn"]) == ("Vishay", "CRCW0603")
    assert (changed["rohs"], changed["datasheet"]) == ("Compliant", "https://example.com/a.pdf")
    (listed,) = ai.use("search_mpns")["rows"]
    assert listed["edit_version"] == changed["edit_version"]

    item = world.approve_it(ada, ben, ManufacturerPart.objects.get())
    text = ai.refused(
        "change_mpn", manufacturer="Vishay", mpn="CRCW0603", edit_version="x", notes="y"
    )
    assert "is approved, so a person has to change it" in text and str(item.pk) in text


def test_a_status_needs_its_source(ai) -> None:
    wanted = {"manufacturer": "Vishay", "mpn": "X1", "confirmed": True}
    assert "status_source: " in ai.refused("create_mpn", **wanted, status="active")
    assert "Say which status" in ai.refused("create_mpn", **wanted, status_source="vishay.com")
    late = ai.refused("create_mpn", **wanted, status="last_buy", status_source="vishay.com")
    assert "last_buy_date: Enter the last order date." in late
    assert not ManufacturerPart.objects.exists() and not Manufacturer.objects.exists()
    made = ai.use(
        "create_mpn",
        **wanted,
        status="last_buy",
        status_source="vishay.com",
        last_buy_date="2027-06-30",
    )
    assert made["mpn"]["status"] == "Last time buy"


def test_an_mpn_for_an_approved_part_waits_at_once(ada, ben, part, ai) -> None:
    world.approved_mpn(ada, ben, "NEW-1")
    wanted = {"kpn": "1102-001", "manufacturer": "vishay", "mpn": "new1"}
    done = ai.use("propose_mpn", **wanted, restriction="Only prototypes")
    assert done["state"] == "In review: it waits for the approval of another person."
    assert done["check_and_send"] == f"{HERE}/reviews/mpn_use/{MpnUse.objects.get().pk}"
    (use,) = done["part"]["mpns"]
    assert use["approval_for_this_part"] == "In review"
    assert "already listed" in ai.refused("propose_mpn", **wanted)
    assert "There is no MPN X9 of Vishay" in ai.refused(
        "propose_mpn", kpn="1102-001", manufacturer="Vishay", mpn="X9"
    )


def test_only_a_person_sends_the_mpn_itself(ada, part, ai) -> None:
    wanted = {"manufacturer": "Vishay", "mpn": "NEW-1"}
    ai.use("create_mpn", **wanted, confirmed=True)
    done = ai.use("propose_mpn", kpn="1102-001", **wanted)
    item = ManufacturerPart.objects.get()
    assert item.state == "draft" and MpnUse.objects.get().state == "in_review"
    assert done["state"].startswith("Draft: the user has to check it")
    assert done["check_and_send"] == f"{HERE}/reviews/mpn/{item.pk}"
    (use,) = done["part"]["mpns"]
    assert (use["mpn_approval"], use["approval_for_this_part"]) == ("Draft", "In review")


# --- CAD data --------------------------------------------------------------


@pytest.fixture
def drawn(ada, ben, part) -> Part:
    """An approved part with approved CAD data that another part uses too."""
    world.cad_for(ada, ben, part)
    other = world.approved_part(ada, ben, part.category, "Other")
    world.cad_for(ada, ben, other)
    return part


def test_choosing_what_the_library_has(ada, ben, resistors, drawn, ai) -> None:
    fresh = world.new_part(ada, resistors, "New")
    known = part_of(ai, fresh.kpn)["cad_data"]
    assert known == {
        "approved": None,
        "open_change": None,
        "in_kicad": None,
        "edit_version": "none",
    }
    wanted = {"kpn": fresh.kpn, "edit_version": "none"}
    assert "There is no symbol “X”" in ai.refused("choose_cad_data", **wanted, symbol="X")
    assert "Nothing was changed." in ai.refused("choose_cad_data", **wanted, reason="x")
    done = ai.use("choose_cad_data", **wanted, symbol="r", footprint="r_0603", value="10k")
    chosen = done["cad_data"]["open_change"]
    assert (chosen["symbol"], chosen["footprint"], chosen["value"]) == ("R", "R_0603", "10k")
    assert chosen["new_in_the_library"] == [] and chosen["has_3d_model"]
    assert "not the current" in ai.refused("choose_cad_data", **wanted, value="1k")
    removed = ai.use(
        "choose_cad_data",
        kpn=fresh.kpn,
        edit_version=done["cad_data"]["edit_version"],
        footprint="",
        value="",
    )["cad_data"]["open_change"]
    assert (removed["footprint"], removed["value"]) == (None, "automatic")


def test_a_footprint_that_other_parts_use(ada, drawn, ai) -> None:
    text = kicad.footprint("R_0603", ("1", "2", "3")).decode()
    wanted = {
        "kpn": "1102-001",
        "edit_version": part_of(ai)["cad_data"]["edit_version"],
        "footprint": text,
    }
    asked = ai.refused("upload_cad_data", **wanted)
    assert "2 parts use it." in asked and "new_version or keep" in asked
    assert CadRevision.objects.count() == 2  # nothing is left of the first try
    done = ai.use("upload_cad_data", **wanted, same_name="new_version", reason="Third pad")
    change = done["cad_data"]["open_change"]
    assert change["other_parts_that_change"] == 1 and change["reason"] == "Third pad"
    (new,) = change["new_in_the_library"]
    assert new["what"] == "Footprint R_0603" and new["differences"]
    assert done["cad_data"]["approved"]["footprint"] == "R_0603"
    assert LibraryItem.objects.get(name="R_0603").current.number == 1


def test_files_can_be_checked_without_saving_them(ada, drawn, ai) -> None:
    wanted = {"kpn": "1102-001", "edit_version": "", "only_check": True}
    before = CadRevision.objects.count()
    symbol = kicad.library(kicad.symbol("Header", ("1", "2", "3"))).decode()
    found = ai.use("upload_cad_data", **wanted, symbol=symbol, footprint=FOOTPRINT)
    assert found["saved"] is False
    assert found["errors"] == ["The footprint has no pad for pin 3."]
    assert (found["symbol"]["name"], found["symbol"]["in_the_library"]) == ("Header", "no")
    assert found["symbol"]["convention"] and found["footprint"]["pads"] == 2
    # The library has it with a 3D model, which the text does not have.
    assert found["footprint"]["in_the_library"] == "another one"
    assert ai.use("upload_cad_data", **wanted, symbol=SYMBOL)["symbol"]["in_the_library"] == (
        "exactly this"
    )
    assert CadRevision.objects.count() == before


def test_files_that_nobody_can_use(ada, part, ai) -> None:
    wanted = {"kpn": "1102-001", "edit_version": "none"}
    assert "Give a symbol, a footprint or both." in ai.refused("upload_cad_data", **wanted)
    several = kicad.library(kicad.symbol("A"), kicad.symbol("B")).decode()
    for check in (True, False):
        text = ai.refused("upload_cad_data", **wanted, symbol=several, only_check=check)
        assert "Give symbol_name: A, B." in text
    assert ai.refused("upload_cad_data", **wanted, symbol="Hello")
    nameless = ai.refused("upload_cad_data", **wanted, footprint="(footprint (layer x))")
    assert "footprint_name: " in nameless
    assert not CadRevision.objects.exists()
    done = ai.use(
        "upload_cad_data",
        **wanted,
        symbol=several,
        symbol_name="B",
        footprint=FOOTPRINT,
        footprint_name="R_new",
    )["cad_data"]["open_change"]
    assert (done["symbol"], done["footprint"]) == ("B", "R_new")


# --- PCB revisions ---------------------------------------------------------


def test_a_new_revision_with_its_bom(ada, part, ai) -> None:
    board = world.new_board(ada, "Control", "A", {"1102-001": 1})
    done = ai.use(
        "start_pcb_revision",
        pcb="control",
        revision="B",
        what_is_new="Smaller",
        tag_or_commit="v2",
        bom_csv="KPN,Qty,Reference\n1102-001,2,R1 R2\n1102-009,1,R3\n",
    )
    revision = PcbRevision.objects.get(name="B")
    assert done["check_and_send"] == f"{HERE}/reviews/pcb_revision/{revision.pk}"
    assert done["pcb_revision"]["bom_problems"] == {"No approved MPN": 1, "Unknown number": 1}
    assert clients_of(revision) == ["Test client"] and clients_of(board) == []

    known = {"pcb": "Control", "revision": "B"}
    version = done["pcb_revision"]["edit_version"]
    assert "Nothing was changed." in ai.refused(
        "change_pcb_revision", **known, edit_version=version
    )
    wrong = ai.refused(
        "change_pcb_revision",
        **known,
        edit_version=version,
        new_name="C",
        bom_csv="KPN,Qty\n1102-001,x\n",
    )
    assert "Row 2" in wrong
    assert PcbRevision.objects.filter(name="B").exists()  # all of it or nothing
    wrong = ai.refused(
        "change_pcb_revision", **known, edit_version=version, tag_or_commit="v" * 101
    )
    assert wrong.startswith("tag_or_commit: ")  # called as in the tool, not as in the database
    changed = ai.use(
        "change_pcb_revision",
        **known,
        edit_version=version,
        new_name="C",
        bom_csv="KPN,Qty\n1102-001,4\n",
    )["pcb_revision"]
    assert (changed["revision"], changed["bom_lines"]) == ("C", 1)
    assert (changed["what_is_new"], changed["tag_or_commit"]) == ("Smaller", "v2")


def test_a_released_revision_never_changes(ada, ben, part, ai) -> None:
    world.use_mpn(ada, ben, part, world.approved_mpn(ada, ben))
    world.released_board(ada, ben, "Control", "A", {"1102-001": 1})
    found = ai.use("get_pcb_revision", pcb="Control")
    assert found["released"] and "edit_version" not in found
    text = ai.refused("change_pcb_revision", pcb="Control", revision="A", edit_version="x")
    assert "is released, so it never changes" in text


def test_a_new_pcb_has_to_be_wanted(ada, part, ai) -> None:
    wanted = {"pcb": "Power", "revision": "A"}
    assert "There is no PCB “Power”" in ai.refused("start_pcb_revision", **wanted)
    text = ai.refused("start_pcb_revision", **wanted, new_pcb=True, bom_csv="nothing")
    assert "No heading" in text and not Pcb.objects.exists()
    ai.use("start_pcb_revision", **wanted, new_pcb=True, description="24 V supply")
    assert Pcb.objects.get().description == "24 V supply"
    text = ai.refused("start_pcb_revision", pcb="Power", revision="B", description="x")
    assert "only for a new PCB" in text


# --- Limits ----------------------------------------------------------------


def test_what_a_client_was_not_given(ada, part, signed_in, ai) -> None:
    reader = signed_in(ada)
    assert "edit_version" not in reader.use("get_part", kpn="1102-001")
    text = reader.refused("create_part", category="1102", description="x")
    assert text == "This connection needs the privilege “Create and edit part drafts”."
    RoleAssignment.objects.filter(user=ada).delete()
    assert "needs the privilege" in ai.refused("create_part", category="1102", description="x")


def test_a_client_that_goes_astray_stops(ada, resistors, ai, monkeypatch) -> None:
    monkeypatch.setattr(workflow, "MOST_THROUGH_CLIENTS", 2)
    world.new_part(ada, resistors, "By hand")  # does not count
    for number in range(2):
        ai.use("create_part", category="1102", description=f"Part {number}")
    text = ai.refused("create_part", category="1102", description="One more")
    assert "There are already 2 open drafts of this kind" in text
    assert Part.objects.count() == 3
    first = part_of(ai, "1102-002")["edit_version"]  # what is there can still be finished
    ai.use("change_part", kpn="1102-002", edit_version=first, description="Better")
