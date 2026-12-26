"""Tools that prepare the symbol and the footprint of a part.

They take the text of KiCad's own files. A 3D model from a STEP file is uploaded on the page of
the part, because no AI model can hand over such a file.
"""

from dataclasses import replace

from pydantic import Field

from partstudio.core.errors import Conflict, Invalid, NeedsConfirmation
from partstudio.domain.cad.checks import check_drawing, check_pair
from partstudio.domain.cad.comparison import differences
from partstudio.domain.cad.contents import text_in
from partstudio.domain.cad.kicad import footprints, symbols
from partstudio.domain.cad.models import CadRevision, ItemKind, LibraryItem
from partstudio.domain.cad.queries import find_items
from partstudio.domain.cad.revisions import (
    Choice,
    SameName,
    approved_cad,
    choose_for_part,
    open_cad,
    upload_for_part,
)
from partstudio.domain.cad.uploads import (
    FOOTPRINTS,
    SYMBOLS,
    File,
    Found,
    check_name,
    read_files,
)
from partstudio.domain.parts.models import Part
from partstudio.interfaces.mcp.facts import check_version, find_part, prepared
from partstudio.interfaces.mcp.library import (
    cad_facts,
    cad_version,
    convention_facts,
    drawing_facts,
    find_item,
)
from partstudio.interfaces.mcp.registry import (
    Arguments,
    Effect,
    Facts,
    FileText,
    Reason,
    Text,
    tool,
)
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

EDIT_VERSION = 'cad_data.edit_version from get_part. For a part without CAD data it is "none".'
FORMAT = "It has to be in the format of KiCad 10 or newer, so with (version {}) or higher."
NEEDED = "Needed if the part, or the symbol or footprint, has an approved version."
REASON = f"What is new. {NEEDED}"
SOURCE = f"Which datasheet you followed, and what is new. {NEEDED}"


def _cad_prepared(user: User, part: Part, revision: CadRevision) -> Facts:
    done = f"The CAD data of {part.kpn} was saved."
    return prepared(done, revision, cad_data=cad_facts(user, part))


class ChooseCadData(Arguments):
    kpn: Text
    edit_version: Text = Field(description=EDIT_VERSION)
    symbol: Text | None = Field(None, description="Name in the library. An empty text removes it.")
    footprint: Text | None = Field(
        None, description="Name in the library. An empty text removes it."
    )
    value: Text | None = Field(
        None,
        description=(
            "What the schematic shows beside the symbol. An empty text means automatic: the first "
            "parameter such as 10 kΩ, or the description."
        ),
    )
    reason: Reason = Field("", description=REASON)


@tool("Choose CAD data", Privilege.PART_VIEW, Privilege.CAD_EDIT, effect=Effect.CHANGES)
def choose_cad_data(user: User, wanted: ChooseCadData) -> Facts:
    """Prepare which symbol and footprint of the library a part gets. search_library finds them.

    Leave out what stays the same. "errors" in the answer must be empty before the user can send
    it, for example because the footprint has no pad for a pin.
    """
    part = find_part(wanted.kpn)
    expected, version = cad_version(part)
    check_version(expected, wanted.edit_version)
    opened = open_cad(part)
    now = opened.assignments.get() if opened else approved_cad(part)
    before = Choice(
        symbol=now.symbol if now else None,
        footprint=now.footprint if now else None,
        value=now.value if now else "",
        change_reason=opened.change_reason if opened else "",
    )
    choice = Choice(
        symbol=_item(ItemKind.SYMBOL, wanted.symbol, before.symbol),
        footprint=_item(ItemKind.FOOTPRINT, wanted.footprint, before.footprint),
        value=before.value if wanted.value is None else wanted.value,
        change_reason=wanted.reason or before.change_reason,
    )
    if choice == before or (not opened and _content(choice) == _content(before)):
        raise Invalid("Nothing was changed.")
    return _cad_prepared(user, part, choose_for_part(user, part, version, choice))


def _content(choice: Choice) -> Choice:
    """A reason alone is no change."""
    return replace(choice, change_reason="")


def _item(kind: ItemKind, name: str | None, now: LibraryItem | None) -> LibraryItem | None:
    if name is None:
        return now
    return find_item(kind, name) if name.strip() else None


class UploadCadData(Arguments):
    kpn: Text
    edit_version: Text = Field(description=EDIT_VERSION)
    symbol: FileText = Field(
        "", description=f"The whole text of a .kicad_sym file. {FORMAT.format(symbols.OLDEST)}"
    )
    symbol_name: Text = Field("", description="Which symbol, if the file has several.")
    footprint: FileText = Field(
        "", description=f"The whole text of a .kicad_mod file. {FORMAT.format(footprints.OLDEST)}"
    )
    footprint_name: Text = Field("", description="Without it, the name in the text.")
    same_name: SameName = Field(
        SameName.ASK,
        description=(
            "If the library has something else with this name. new_version: this replaces it for "
            "all parts. keep: the part gets what the library has. Ask the user before you choose."
        ),
    )
    reason: Reason = Field("", description=SOURCE)
    only_check: bool = Field(False, description="true: only say what is wrong, and save nothing.")


@tool("Upload CAD data", Privilege.PART_VIEW, Privilege.CAD_EDIT, effect=Effect.CHANGES)
def upload_cad_data(user: User, wanted: UploadCadData) -> Facts:
    """Prepare a new symbol, a new footprint or both for a part, from the text of KiCad's files.

    First call search_library, because many parts can share a symbol or footprint, and then
    choose_cad_data is enough. Call it with only_check first, and correct "errors" and what the
    convention says must be different. Pins and pads must be as in the datasheet: say in "reason"
    which one you used, and tell the user.

    KiCad's own library has the usual symbols and footprints, such as those for 0402 resistors.
    They are files on the user's computer: take their text instead of drawing them again. A file
    of an older KiCad has to be saved again by the user in KiCad, because a new version number
    alone would change its meaning. The user also uploads a 3D model, on the page of the part.
    """
    part = find_part(wanted.kpn)
    files = _files(wanted)
    if wanted.only_check:
        return _check(files, wanted.symbol_name)
    expected, version = cad_version(part)
    check_version(expected, wanted.edit_version)
    try:
        revision = upload_for_part(
            user, part, version, files, symbol=wanted.symbol_name, same_name=wanted.same_name
        )
    except NeedsConfirmation as error:
        raise _which(error) from error
    if wanted.reason.strip():
        now = revision.assignments.get()
        choice = Choice(now.symbol, now.footprint, now.value, wanted.reason)
        revision = choose_for_part(user, part, revision.version, choice)
    return _cad_prepared(user, part, revision)


def _files(wanted: UploadCadData) -> list[File]:
    files = []
    if wanted.symbol.strip():
        files.append(File(f"symbol{SYMBOLS}", wanted.symbol.encode()))
    if wanted.footprint.strip():
        name = wanted.footprint_name.strip() or footprints.name_in(wanted.footprint)
        if problem := check_name(name):
            raise Invalid(fields={"footprint_name": problem})
        files.append(File(f"{name}{FOOTPRINTS}", wanted.footprint.encode()))
    if not files:
        raise Invalid("Give a symbol, a footprint or both.")
    return files


def _which(error: NeedsConfirmation) -> Conflict:
    """Here the user has to choose. A simple yes would not say what they want."""
    if names := error.details.get("symbols"):
        return Conflict(f"{error} Give symbol_name: {', '.join(names)}.")
    return Conflict(f"{error} Ask the user which same_name they want: new_version or keep.")


def _check(files: list[File], symbol_name: str) -> Facts:
    try:
        found = {one.kind: one for one in read_files(files, single=True, symbol=symbol_name).items}
    except NeedsConfirmation as error:
        raise _which(error) from error
    symbol, footprint = found.get(ItemKind.SYMBOL), found.get(ItemKind.FOOTPRINT)
    fits = check_pair(
        symbol.facts if symbol else None,
        footprint.facts if footprint else None,
        footprint.name if footprint else "",
    )
    return {
        "saved": False,
        "errors": list(fits.errors),
        "notes": list(fits.notes),
        "symbol": _checked(symbol) if symbol else None,
        "footprint": _checked(footprint) if footprint else None,
    }


def _checked(found: Found) -> Facts:
    known = find_items(kind=found.kind).filter(name__iexact=found.name).first()
    same = known is not None and known.shown.fingerprint == found.fingerprint
    text = text_in(found.kind, found.name, found.content)
    return {
        "name": found.name,
        **drawing_facts(found.kind, dict(found.facts)),
        "in_the_library": "exactly this" if same else "another one" if known else "no",
        "differences": differences(known.shown.facts, found.facts) if known and not same else [],
        "convention": convention_facts(check_drawing(found.kind, found.name, text)),
    }
