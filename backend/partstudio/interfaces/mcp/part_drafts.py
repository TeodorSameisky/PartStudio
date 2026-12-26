"""Tools that prepare parts and MPNs. A person checks everything and sends it for approval.

An approved MPN can only be changed on its page, because such a change counts at once.
"""

from datetime import date

from pydantic import Field

from partstudio.core.errors import Conflict, Invalid, NeedsConfirmation
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.manufacturers.mpns import MpnDetails, set_status, update_mpn
from partstudio.domain.manufacturers.mpns import create_mpn as create_new_mpn
from partstudio.domain.parts import avl, revisions
from partstudio.domain.parts.models import Category, Organisation, Part
from partstudio.domain.parts.queries import find_parts
from partstudio.domain.parts.revisions import PartContent, PartIdentity, editable_revision
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import (
    address,
    by_parameter,
    check_version,
    edit_version,
    find_category,
    find_mpn,
    find_organisation,
    find_part,
    mpn_facts,
    named,
    parameters_by_name,
    prepared,
)
from partstudio.interfaces.mcp.parts import part_facts
from partstudio.interfaces.mcp.registry import (
    Arguments,
    Effect,
    Facts,
    Notes,
    Reason,
    Text,
    WebAddress,
    tool,
)
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

VALUES = (
    'Parameter name to value, such as {"Resistance": "10k"}. Numbers are in the unit of the '
    "parameter, and a prefix such as k, m or u is fine. list_categories has the names."
)
CONFIRMED = Field(
    False, description="true only after the user has confirmed what an earlier call doubted."
)
EDIT_VERSION = "The edit_version that you have read. It shows that nobody changed it since then."
# What the fields of an MPN are called here.
MPN_NAMES = {"datasheet_url": "datasheet", "source": "status_source"}


# --- Parts -----------------------------------------------------------------


class CreatePart(Arguments):
    category: Text = Field(description="Code or name of the category.")
    description: Text = Field(
        min_length=1,
        description="Short, like those of similar parts. For example: Resistor 10k 1% 0402",
    )
    values: dict[Text, Text] = Field(default_factory=dict, max_length=50, description=VALUES)
    notes: Notes = ""
    organisation: Text = Field(
        "", description="Whose number the part gets. Needed if there are several."
    )
    kpn: Text = Field(
        "",
        description="Only for an organisation that does not issue numbers: the one it already has.",
    )
    confirmed: bool = CONFIRMED


@tool("Create a part", Privilege.PART_VIEW, Privilege.PART_DRAFT, effect=Effect.ADDS)
def create_part(user: User, wanted: CreatePart) -> Facts:
    """Create a new internal part as a draft. It gets the next free number (KPN).

    First call search_parts with its values, because the company may have the part already, and a
    number exists for ever. Then add its MPNs with propose_mpn, and its symbol and footprint with
    choose_cad_data or upload_cad_data. The user sends all of it for approval together.

    "required_values_missing" in the answer has to be filled in before. "still_without" names what
    most parts have and this one does not yet: it can be sent like that, but tell the user.
    """
    category, organisation = find_category(wanted.category), _organisation(wanted.organisation)
    _check_new(category, wanted)
    content = PartContent(
        description=wanted.description,
        notes=wanted.notes,
        values=by_parameter(category, wanted.values),
    )
    with parameters_by_name(category):
        if wanted.kpn.strip():
            identity = PartIdentity(organisation, category, wanted.kpn)
            part = revisions.create_existing_part(user, identity, content)
        else:
            part = revisions.create_part(user, organisation, category, content)
    return _part_prepared(user, part, f"{part.kpn} was created.")


def _organisation(name: str) -> Organisation:
    if name.strip():
        return find_organisation(name)
    possible = [one for one in Organisation.objects.all() if one.pattern or one.takes_existing]
    if len(possible) == 1:
        return possible[0]
    names = ", ".join(one.name for one in possible) or "none"
    raise Invalid(f"Say which organisation the part belongs to. Possible: {names}.")


def _check_new(category: Category, wanted: CreatePart) -> None:
    """Two parts with the same text are nearly always one part."""
    text = wanted.description.strip()
    same = find_parts(category=category).filter(shown__description__iexact=text)
    if not wanted.confirmed and (kpns := list(same.values_list("kpn", flat=True)[:5])):
        raise NeedsConfirmation([f"{', '.join(kpns)} has exactly this description."])


def _part_prepared(user: User, part: Part, what: str) -> Facts:
    part = find_part(part.kpn)
    return prepared(what, editable_revision(part), part=part_facts(user, part))


class ChangePart(Arguments):
    kpn: Text
    edit_version: Text = Field(description=EDIT_VERSION)
    reason: Reason = Field(
        "", description="Why the part changes. Needed unless it was never approved."
    )
    description: Text | None = None
    notes: Notes | None = Field(None, description="Replaces all notes.")
    values: dict[Text, Text] = Field(
        default_factory=dict,
        max_length=50,
        description=f"Only what changes. An empty text removes a value. {VALUES}",
    )


@tool("Change a part", Privilege.PART_VIEW, Privilege.PART_DRAFT, effect=Effect.CHANGES)
def change_part(user: User, wanted: ChangePart) -> Facts:
    """Prepare a change of an internal part: its description, values or notes.

    An approved part stays as it is, and the change becomes the draft of its next revision. What
    is a draft already is changed itself. Leave out what stays the same.
    """
    part = find_part(wanted.kpn)
    source = editable_revision(part)
    check_version(edit_version(source), wanted.edit_version)
    content = PartContent(
        description=source.description if wanted.description is None else wanted.description,
        notes=source.notes if wanted.notes is None else wanted.notes,
        values=by_parameter(part.category, wanted.values),
    )
    reason = wanted.reason or (source.change_reason if source.is_open else "")
    with parameters_by_name(part.category):
        changed = revisions.change_part(
            user, part, source.pk, source.version, content, reason=reason
        )
    return _part_prepared(user, part, f"Revision {changed.number} of {part.kpn} was changed.")


# --- MPNs ------------------------------------------------------------------


class _Status(Arguments):
    status: MpnStatus | None = Field(None, description="Only if you know it from a source.")
    status_source: Reason = Field(
        "", description="Where the status is from, such as the address of the maker's page."
    )
    last_buy_date: date | None = Field(None, description="Needed for the status last_buy.")


class CreateMpn(_Status):
    manufacturer: Text
    mpn: Text = Field(description="The complete order number, as the manufacturer writes it.")
    description: Text = ""
    datasheet: WebAddress = Field("", description="Address of the datasheet.")
    rohs: Rohs = Field(Rohs.UNKNOWN, description="Only if you know it from a source.")
    custom_made: bool = Field(False, description="Made to our specification.")
    notes: Notes = ""
    confirmed: bool = CONFIRMED


@tool("Create an MPN", Privilege.PART_VIEW, Privilege.SOURCE_DRAFT, effect=Effect.ADDS)
def create_mpn(user: User, wanted: CreateMpn) -> Facts:
    """Enter a manufacturer part number that search_mpns does not find, as a draft.

    propose_mpn can add it to a part right away. Nobody has to approve it before.

    An unknown manufacturer or an MPN that looks like another one needs the user's confirmation.
    The name of a manufacturer counts as confirmed if the user wrote it exactly like this and it
    looks like no other one.
    """
    details = MpnDetails(
        manufacturer=wanted.manufacturer,
        mpn=wanted.mpn,
        description=wanted.description,
        datasheet_url=wanted.datasheet,
        rohs=wanted.rohs,
        custom_made=wanted.custom_made,
        notes=wanted.notes,
    )
    with named(**MPN_NAMES):
        item = create_new_mpn(user, details, confirmed=wanted.confirmed)
        item = _with_status(user, item, wanted)
    return _mpn_prepared(item, f"{item} was created.")


def _with_status(user: User, item: ManufacturerPart, wanted: _Status) -> ManufacturerPart:
    if wanted.status is None:
        if wanted.status_source.strip() or wanted.last_buy_date:
            raise Invalid(fields={"status": "Say which status the source names."})
        return item
    return set_status(
        user,
        item,
        status=wanted.status,
        source=wanted.status_source,
        last_buy_date=wanted.last_buy_date,
    )


def _mpn_prepared(item: ManufacturerPart, what: str) -> Facts:
    facts = {
        **mpn_facts(item),
        "description": item.description,
        "notes": item.notes,
        "edit_version": edit_version(item),
    }
    return prepared(what, item, mpn=facts)


class ChangeMpn(_Status):
    manufacturer: Text = Field(description="As it is now.")
    mpn: Text = Field(description="As it is now.")
    edit_version: Text = Field(description=EDIT_VERSION)
    new_manufacturer: Text | None = Field(None, min_length=1)
    new_mpn: Text | None = Field(None, min_length=1)
    description: Text | None = None
    datasheet: WebAddress | None = None
    rohs: Rohs | None = None
    custom_made: bool | None = None
    notes: Notes | None = Field(None, description="Replaces all notes.")
    confirmed: bool = CONFIRMED


@tool("Change an MPN", Privilege.PART_VIEW, Privilege.SOURCE_DRAFT, effect=Effect.CHANGES)
def change_mpn(user: User, wanted: ChangeMpn) -> Facts:
    """Change an MPN that is still a draft. search_mpns has its edit_version.

    Leave out what stays the same. An approved MPN can only be changed by a person on its page,
    because that counts at once.
    """
    item = find_mpn(wanted.manufacturer, wanted.mpn)
    if item.is_approved:
        raise Conflict(
            f"{item} is approved, so a person has to change it: {address(links.mpn(item.pk))}"
        )
    check_version(edit_version(item), wanted.edit_version)

    def new[T](value: T | None, now: T) -> T:
        return now if value is None else value

    details = MpnDetails(
        manufacturer=new(wanted.new_manufacturer, item.manufacturer.name),
        mpn=new(wanted.new_mpn, item.mpn),
        description=new(wanted.description, item.description),
        datasheet_url=new(wanted.datasheet, item.datasheet_url),
        rohs=new(wanted.rohs, item.rohs),
        custom_made=new(wanted.custom_made, item.custom_made),
        notes=new(wanted.notes, item.notes),
    )
    before = item.version
    with named(**MPN_NAMES):
        item = update_mpn(user, item, before, details, confirmed=wanted.confirmed)
        if item.version == before and wanted.status is None:
            raise Invalid("Nothing was changed.")
        item = _with_status(user, item, wanted)
    return _mpn_prepared(item, f"{item} was changed.")


class ProposeMpn(Arguments):
    kpn: Text = Field(description="The part that may use the MPN.")
    manufacturer: Text
    mpn: Text
    restriction: Reason = Field("", description="Such as: only for prototypes.")
    reason: Reason = Field("", description="Why it fits, for the reviewer.")


@tool("Propose an MPN", Privilege.PART_VIEW, Privilege.SOURCE_DRAFT, effect=Effect.ADDS)
def propose_mpn(user: User, wanted: ProposeMpn) -> Facts:
    """Propose that a part may use an MPN. The MPN itself can still be a draft.

    For a new part, the user sends the part and its MPNs for approval together. For an approved
    part, this asks the approvers at once, so do it only if the user wants that. In both cases
    they have to approve the MPN itself first.

    Compare every value of the part with the datasheet before, or tell the user that you had none.
    """
    part, item = find_part(wanted.kpn), find_mpn(wanted.manufacturer, wanted.mpn)
    use = avl.propose_mpn(user, part, item, restriction=wanted.restriction, reason=wanted.reason)
    # If the approvers were asked now, a person has to send them the MPN too.
    alone = item.state == State.DRAFT and avl.waits_now(use)
    done = f"{item} was proposed for {part.kpn}."
    return prepared(done, item if alone else use, part=part_facts(user, part))
