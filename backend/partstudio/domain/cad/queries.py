"""Find symbols and footprints, and what the library says about parts."""

from collections.abc import Iterable
from uuid import UUID

from django.db.models import Case, Q, QuerySet, When
from django.db.models.functions import Lower

from partstudio.domain.cad.fitting import newest
from partstudio.domain.cad.models import (
    Assignment,
    CadRevision,
    ItemKind,
    ItemVersion,
    LibraryItem,
    PartCad,
    Tool,
)
from partstudio.domain.parts.models import Part
from partstudio.platform.audit.log import about
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.reviews.models import OPEN, State

# In the library, or waiting to get into it. What was given up is only found in the history.
THERE = Q(current__isnull=False) | Q(shown__revision__state__in=OPEN)


def find_items(
    *, query: str = "", kind: str = "", tool: str = Tool.KICAD, unused: bool = False
) -> QuerySet[LibraryItem]:
    """Every word is part of the name, the description or the keywords.

    The name itself comes first and then what begins with it, or R would be lost among all others.
    """
    items = LibraryItem.objects.filter(THERE, tool=tool).select_related("shown__revision__part")
    if kind:
        items = items.filter(kind=kind)
    if name := query.strip():
        exact, begins = When(name__iexact=name, then=0), When(name__istartswith=name, then=1)
        items = items.order_by(Case(exact, begins, default=2), Lower("name"))
    for word in query.split():
        items = items.filter(
            Q(name__icontains=word)
            | Q(shown__facts__description__icontains=word)
            | Q(shown__facts__keywords__icontains=word)
        )
    if unused:
        for side in ItemKind.values:
            used = PartCad.objects.filter(**{f"current__{side}__isnull": False})
            items = items.exclude(pk__in=used.values(f"current__{side}"))
    return items


def parts_using(item: LibraryItem) -> QuerySet[Part]:
    valid = PartCad.objects.filter(**{f"current__{item.kind}": item})
    return Part.objects.filter(pk__in=valid.values("part"))


def cad_of(part_ids: Iterable[UUID], tool: str = Tool.KICAD) -> dict[UUID, Assignment]:
    """The approved CAD data of these parts."""
    rows = PartCad.objects.filter(part__in=list(part_ids), tool=tool).select_related(
        "current__symbol__current", "current__footprint__current"
    )
    return {row.part_id: row.current for row in rows}


def contents_of(revision: CadRevision) -> QuerySet[ItemVersion]:
    """What is new with a revision: first the symbols, then the footprints."""
    new = revision.versions.select_related("item", "file", "revision")
    return new.order_by("-item__kind", Lower("item__name"))


def versions_shown(revision: CadRevision, items: Iterable[UUID]) -> dict[UUID, ItemVersion]:
    """The version of each item that a revision speaks about.

    That is its own one, or what was valid when it was decided. For an open one that is now.
    """
    own = {version.item_id: version for version in contents_of(revision)}
    others = [pk for pk in items if pk not in own]
    if revision.decided_at is None:
        return newest(others) | own
    valid = _approved(others).filter(revision__decided_at__lte=revision.decided_at)
    return {version.item_id: version for version in valid} | own


def versions_before(revision: CadRevision) -> dict[UUID, ItemVersion]:
    """What the new versions of a revision replace."""
    numbers = {version.item_id: version.number for version in contents_of(revision)}
    return {
        version.item_id: version
        for version in _approved(numbers)
        if version.number < numbers[version.item_id]
    }


def _approved(items: Iterable[UUID]) -> QuerySet[ItemVersion]:
    """The newest ones last."""
    versions = ItemVersion.objects.filter(item__in=list(items), revision__state=State.APPROVED)
    return versions.select_related("item", "revision").order_by("number")


def assignment_before(revision: CadRevision) -> Assignment | None:
    """What the part had until then."""
    earlier = Assignment.objects.filter(
        part=revision.part, revision__tool=revision.tool, revision__state=State.APPROVED
    ).exclude(revision=revision)
    if revision.decided_at:
        earlier = earlier.filter(revision__decided_at__lt=revision.decided_at)
    return earlier.order_by("-revision__decided_at").first()


def versions_of(item: LibraryItem) -> QuerySet[ItemVersion]:
    return item.versions.select_related(
        "revision__part", "revision__created_by", "revision__decided_by", "file"
    )


def events_of_part(part: Part) -> QuerySet[AuditEvent]:
    """What happened to the CAD data of a part."""
    return AuditEvent.objects.filter(about(CadRevision.objects.filter(part=part)))
