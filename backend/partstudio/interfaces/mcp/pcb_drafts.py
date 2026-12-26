"""Tools that prepare the next revision of a PCB. A person checks it and sends it for the release.

Manufacturing files such as Gerbers are uploaded on its page.
"""

import io

from pydantic import Field

from partstudio.core.errors import Conflict, Invalid
from partstudio.domain.products import pcbs
from partstudio.domain.products.models import PcbRevision
from partstudio.domain.products.pcbs import PcbDetails, RevisionDetails
from partstudio.interfaces.mcp.facts import (
    check_version,
    edit_version,
    find_pcb,
    find_revision,
    named,
    prepared,
)
from partstudio.interfaces.mcp.products import BOM_FILE, revision_facts
from partstudio.interfaces.mcp.registry import (
    Arguments,
    Effect,
    Facts,
    FileText,
    Notes,
    Reason,
    Text,
    WebAddress,
    tool,
)
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

BOM_NAME = "bom.csv"
# What the fields of a revision are called here.
NAMES = {"notes": "what_is_new", "repository_ref": "tag_or_commit"}


def _revision_prepared(user: User, revision: PcbRevision, what: str) -> Facts:
    return prepared(what, revision, pcb_revision=revision_facts(user, revision))


def _with_bom(user: User, revision: PcbRevision, text: str) -> PcbRevision:
    content = io.BytesIO(text.encode())
    return pcbs.upload_bom(user, revision, revision.version, BOM_NAME, content)


class StartPcbRevision(Arguments):
    pcb: Text = Field(description="Name of the PCB.")
    revision: Text = Field(min_length=1, description="Name of the new one, such as B or 1.2.")
    what_is_new: Notes = ""
    tag_or_commit: Text = Field("", description="In the repository of the PCB.")
    bom_csv: FileText = Field("", description=BOM_FILE)
    new_pcb: bool = Field(
        False, description="true only if the PCB does not exist and the user wants to create it."
    )
    description: Reason = Field("", description="What the PCB is. Only for a new PCB.")
    repository: WebAddress = Field(
        "", description="Web address of the design files. Only for a new PCB."
    )


@tool("Start a PCB revision", Privilege.PRODUCT_VIEW, Privilege.PRODUCT_EDIT, effect=Effect.ADDS)
def start_pcb_revision(user: User, wanted: StartPcbRevision) -> Facts:
    """Prepare a new revision of a PCB with its BOM, as a draft. It can also create the PCB.

    First call check_bom_file, and tell the user about lines with a problem. The user uploads the
    manufacturing files on the page of the revision.
    """
    if wanted.new_pcb:
        details = PcbDetails(wanted.pcb, wanted.description, wanted.repository)
        with named(name="pcb", repository_url="repository"):
            pcb = pcbs.create_pcb(user, details)
    elif wanted.description or wanted.repository:
        raise Invalid("description and repository are only for a new PCB.")
    else:
        pcb = find_pcb(wanted.pcb)
    first = RevisionDetails(wanted.revision, wanted.what_is_new, wanted.tag_or_commit)
    with named(name="revision", **NAMES):
        revision = pcbs.start_revision(user, pcb, first)
    if wanted.bom_csv.strip():
        revision = _with_bom(user, revision, wanted.bom_csv)
    revision = find_revision(pcb, revision.name)
    return _revision_prepared(user, revision, f"{revision} was created.")


class ChangePcbRevision(Arguments):
    pcb: Text = Field(description="Name of the PCB.")
    revision: Text = Field(min_length=1, description="Name of the draft, as it is now.")
    edit_version: Text = Field(description="From get_pcb_revision.")
    new_name: Text | None = Field(None, min_length=1)
    what_is_new: Notes | None = None
    tag_or_commit: Text | None = None
    bom_csv: FileText | None = Field(
        None, min_length=1, description=f"Replaces the whole BOM. {BOM_FILE}"
    )


@tool(
    "Change a PCB revision", Privilege.PRODUCT_VIEW, Privilege.PRODUCT_EDIT, effect=Effect.CHANGES
)
def change_pcb_revision(user: User, wanted: ChangePcbRevision) -> Facts:
    """Change a PCB revision that is still a draft: its BOM, its name or what is new.

    Leave out what stays the same. A released revision never changes; start a new one instead.
    """
    revision = find_revision(find_pcb(wanted.pcb), wanted.revision)
    if not revision.is_open:
        raise Conflict(f"{revision} is released, so it never changes. Call start_pcb_revision.")
    check_version(edit_version(revision), wanted.edit_version)
    before = RevisionDetails(revision.name, revision.notes, revision.repository_ref)
    after = RevisionDetails(
        before.name if wanted.new_name is None else wanted.new_name,
        before.notes if wanted.what_is_new is None else wanted.what_is_new,
        before.repository_ref if wanted.tag_or_commit is None else wanted.tag_or_commit,
    )
    if after == before and wanted.bom_csv is None:
        raise Invalid("Nothing was changed.")
    if after != before:
        with named(name="new_name", **NAMES):
            revision = pcbs.update_revision(user, revision, revision.version, after)
    if wanted.bom_csv is not None:
        revision = _with_bom(user, revision, wanted.bom_csv)
    revision = find_revision(revision.pcb, revision.name)
    return _revision_prepared(user, revision, f"{revision} was changed.")
