"""The audit log, and the history of single items that other files show with it."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.db.models import QuerySet
from ninja import Query, Router
from pydantic import BaseModel

from partstudio.interfaces import links
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person_or_none
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.audit.search import actors, find_events
from partstudio.platform.audit.vocabulary import areas, label
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Audit log"])


class AuditChange(BaseModel):
    name: str
    before: str
    after: str


class AuditEntry(BaseModel):
    id: UUID
    at: datetime
    person: PersonRef | None  # nobody: the system did it
    person_name: str  # as it was at that time
    via: str  # the AI client that they used
    action: str
    item: str
    link: str | None  # to its page, if it still exists and this person may open it
    is_new: bool  # there was nothing before
    changes: list[AuditChange]
    reason: str


_FIRST = ("name", "description")


def _readable(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(map(_readable, value))
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "" if value is None else str(value)


def _difference(old: Sequence[Any], new: Sequence[Any]) -> str:
    """Only what was added to a list or removed from it."""
    added, removed = [x for x in new if x not in old], [x for x in old if x not in new]
    parts = [("added", added), ("removed", removed)]
    return "; ".join(f"{word} {_readable(items)}" for word, items in parts if items)


_ABBREVIATIONS = {"ems": "EMS", "mpn": "MPN", "pcb": "PCB", "rohs": "RoHS"}


def _changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[AuditChange]:
    names = sorted({*before, *after}, key=lambda name: (name not in _FIRST, name.casefold()))
    rows = []
    for name in names:
        old, new = before.get(name), after.get(name)
        if isinstance(old, list) and isinstance(new, list):
            texts = "", _difference(old, new)
        else:
            texts = _readable(old), _readable(new)
        if texts[0] != texts[1]:
            rows.append(AuditChange(name=_title(name), before=texts[0], after=texts[1]))
    return rows


def _title(name: str) -> str:
    """Parameters are recorded with their own name, everything else as in the code."""
    text = name.replace("_", " ")
    return _ABBREVIATIONS.get(name) or text[:1].upper() + text[1:]


def present(user: User, events: Sequence[AuditEvent]) -> list[AuditEntry]:
    """Readable events, with links to what this person may open."""
    pages = links.for_items(user, [(event.entity_type, event.entity_id) for event in events])
    return [
        AuditEntry(
            id=event.pk,
            at=event.at,
            person=person_or_none(event.actor),
            person_name=event.actor_label,
            via=event.via,
            action=label(event.action),
            item=event.entity_label,
            link=pages.get((event.entity_type, event.entity_id)),
            is_new=not event.before,
            changes=_changes(event.before or {}, event.after or {}),
            reason=event.reason,
        )
        for event in events
    ]


def history(user: User, events: QuerySet[AuditEvent], wanted: PageQuery) -> Page[AuditEntry]:
    """What happened to an item. Who may see the item may see its history."""
    return page_of_rows(events.select_related("actor"), wanted, lambda rows: present(user, rows))


class AuditQuery(PageQuery):
    q: str = ""
    person: UUID | None = None
    system: bool = False  # only what PartStudio did by itself
    ai: bool = False  # only what people did through an AI client
    area: str = ""
    first: date | None = None
    last: date | None = None


@router.get("/audit-events", response=Page[AuditEntry])
def list_audit_events(request: Request, query: Query[AuditQuery]) -> Page[AuditEntry]:
    require(request.user, Privilege.AUDIT_VIEW)
    events = find_events(
        query=query.q,
        actor=query.person,
        by_system=query.system,
        by_ai=query.ai,
        area=query.area,
        first=query.first,
        last=query.last,
    )
    return history(request.user, events, query)


class AuditArea(BaseModel):
    code: str
    name: str


class AuditFilters(BaseModel):
    people: list[NamedRef]
    areas: list[AuditArea]


@router.get("/audit-filters", response=AuditFilters)
def get_audit_filters(request: Request) -> AuditFilters:
    """What the log can be filtered by."""
    require(request.user, Privilege.AUDIT_VIEW)
    return AuditFilters(
        people=[NamedRef(id=pk, name=name) for pk, name in actors()],
        areas=sorted(
            (AuditArea(code=area.code, name=area.name) for area in areas.values()),
            key=lambda area: area.name,
        ),
    )
