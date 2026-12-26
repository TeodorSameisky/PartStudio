"""The library: all symbols and footprints, their versions and the parts that use them."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from ninja import File, Form, Query, Router, UploadedFile
from pydantic import BaseModel

from partstudio.core.models import get
from partstudio.domain.cad import revisions
from partstudio.domain.cad.models import ItemKind, LibraryItem
from partstudio.domain.cad.queries import find_items, parts_using, versions_of
from partstudio.domain.cad.views import drawing_id
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.cad import (
    CadChange,
    ItemVersionInfo,
    PartName,
    cad_change,
    cad_files,
    part_name,
    version_infos,
)
from partstudio.interfaces.api.common import PersonRef, person, person_or_none
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.interfaces.api.reviews import ReviewRef, review_ref
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

router = Router(tags=["Library"])


# --- List ------------------------------------------------------------------


class LibraryRow(BaseModel):
    id: UUID
    kind: ItemKind
    name: str
    description: str
    connections: int  # pins or pads
    state: State  # approved, or the state of the first version
    version: UUID
    drawing: str
    parts: int  # that use it


class LibraryQuery(PageQuery):
    q: str = ""
    kind: ItemKind | None = None
    unused: bool = False


def _rows(items: Sequence[LibraryItem]) -> list[LibraryRow]:
    used = revisions.count_parts(items)
    return [
        LibraryRow(
            id=item.pk,
            kind=ItemKind(item.kind),
            name=item.name,
            description=item.shown.facts["description"],
            connections=len(item.shown.facts["pins" if item.kind == "symbol" else "pads"]),
            state=State(item.shown.revision.state),
            version=item.shown_id,
            drawing=drawing_id(item.shown),
            parts=used[item.pk],
        )
        for item in items
    ]


@router.get("/library", response=Page[LibraryRow])
def list_library(request: Request, query: Query[LibraryQuery]) -> Page[LibraryRow]:
    require(request.user, Privilege.PART_VIEW)
    found = find_items(query=query.q, kind=query.kind or "", unused=query.unused)
    return page_of_rows(found, query, _rows)


# --- One symbol or footprint -----------------------------------------------


class LibraryVersionRow(BaseModel):
    id: UUID
    number: int
    state: State
    replaced: bool  # there is a newer approved version
    change: ReviewRef  # that brought it
    created_at: datetime
    created_by: PersonRef
    decided_at: datetime | None
    decided_by: PersonRef | None
    drawing: str


class LibraryItemDetail(BaseModel):
    id: UUID
    kind: ItemKind
    name: str
    shown: ItemVersionInfo  # the approved version, or the latest if none is approved
    versions: list[LibraryVersionRow]
    parts: int
    can_edit: bool  # upload a new version
    can_download: bool


def _detail(user: User, pk: UUID) -> LibraryItemDetail:
    item = get(LibraryItem.objects.select_related("shown__item", "shown__revision"), pk=pk)
    versions = list(versions_of(item))
    waiting = any(version.revision.is_open for version in versions)
    return LibraryItemDetail(
        id=item.pk,
        kind=ItemKind(item.kind),
        name=item.name,
        shown=version_infos([item.shown])[item.shown.pk],
        versions=[
            LibraryVersionRow(
                id=version.pk,
                number=version.number,
                state=State(version.revision.state),
                replaced=version.revision.is_approved and version.pk != item.current_id,
                change=review_ref(version.revision),
                created_at=version.revision.created_at,
                created_by=person(version.revision.created_by),
                decided_at=version.revision.decided_at,
                decided_by=person_or_none(version.revision.decided_by),
                drawing=drawing_id(version),
            )
            for version in versions
        ],
        parts=revisions.count_parts([item])[item.pk],
        can_edit=user.may(Privilege.CAD_EDIT) and item.current_id is not None and not waiting,
        can_download=user.may(Privilege.CAD_DOWNLOAD),
    )


@router.get("/library/{uuid:item_id}", response=LibraryItemDetail)
def get_library_item(request: Request, item_id: UUID) -> LibraryItemDetail:
    require(request.user, Privilege.PART_VIEW)
    return _detail(request.user, item_id)


@router.get("/library/{uuid:item_id}/parts", response=Page[PartName])
def list_library_item_parts(
    request: Request, item_id: UUID, query: Query[PageQuery]
) -> Page[PartName]:
    """The parts that use it."""
    require(request.user, Privilege.PART_VIEW)
    parts = parts_using(get(LibraryItem, pk=item_id)).select_related("shown")
    return page_of_rows(
        parts.order_by("kpn_order", "kpn"), query, lambda rows: [part_name(row) for row in rows]
    )


class NewItemVersion(BaseModel):
    change_reason: str


@router.post("/library/{uuid:item_id}/versions", response={201: CadChange})
def create_library_version(
    request: Request,
    item_id: UUID,
    data: Form[NewItemVersion],
    files: File[list[UploadedFile]],
) -> CadChange:
    """Begin a change with another file of the same name, or with another 3D model."""
    item = get(LibraryItem.objects.select_related("shown__file", "shown__item"), pk=item_id)
    change = revisions.new_version(request.user, item, data.change_reason, cad_files(files))
    return cad_change(request.user, change.pk)
