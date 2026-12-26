"""Search, the health of BOMs, and what needs attention to keep parts available."""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from ninja import Query, Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.domain.parts.avl import proposed_mpns
from partstudio.domain.parts.models import Part
from partstudio.domain.products.models import Product
from partstudio.domain.products.usage import Board, needs_of, product_needs
from partstudio.insights import health, search, sustaining
from partstudio.insights.used_parts import UsedPart
from partstudio.interfaces import links
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import (
    BomPlace,
    MpnRef,
    ProductRef,
    bom_places,
    mpn_ref,
    product_ref,
)
from partstudio.interfaces.api.paging import Page, PageQuery, page_of
from partstudio.interfaces.api.pcbs import find_revision
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Insights"])


# --- Search ----------------------------------------------------------------


class SearchHit(BaseModel):
    key: str
    name: str
    about: str
    link: str


class SearchArea(BaseModel):
    area: Literal["parts", "mpns", "library", "products", "pcbs"]
    total: int
    items: list[SearchHit]


class SearchAnswer(BaseModel):
    areas: list[SearchArea]
    only: str | None  # the page that must be meant, if there is no doubt


class SearchQuery(BaseModel):
    q: str = ""
    most: int = Field(20, ge=1, le=50)  # per area


@router.get("/search", response=SearchAnswer)
def search_everything(request: Request, query: Query[SearchQuery]) -> SearchAnswer:
    """Only finds what the person may see."""
    found = search.search(request.user, query.q, most=query.most)
    only = search.only_match(found)
    return SearchAnswer(
        areas=[
            SearchArea.model_validate(
                {
                    "area": hits.area,
                    "total": hits.total,
                    "items": [
                        SearchHit(
                            key=hit.key,
                            name=hit.name,
                            about=hit.about,
                            link=links.AREAS[hits.area](hit.key),
                        )
                        for hit in hits.items
                    ],
                }
            )
            for hits in found
        ],
        only=links.AREAS[only[0]](only[1].key) if only else None,
    )


# --- Health ----------------------------------------------------------------


class HealthProblem(BaseModel):
    topic: health.HealthTopic
    level: health.HealthLevel
    text: str


class HealthRow(BaseModel):
    kpn: str
    known: bool
    description: str
    places: list[BomPlace]
    mpns: list[MpnRef]
    problems: list[HealthProblem]


class HealthSummary(BaseModel):
    topic: health.HealthTopic
    problems: int  # lines
    warnings: int
    unknown: int  # could not be checked, because no MPN is approved


class BomHealth(BaseModel):
    parts: int
    summaries: list[HealthSummary]
    lines: list[HealthRow]  # only those with a problem, the worst first


def _health(found: health.Health) -> BomHealth:
    return BomHealth(
        parts=len(found.lines),
        summaries=[
            HealthSummary(
                topic=one.topic,
                problems=one.problems,
                warnings=one.warnings,
                unknown=one.unknown,
            )
            for one in found.summaries
        ],
        lines=[
            HealthRow(
                kpn=line.need.kpn,
                known=line.part is not None,
                description=line.description,
                places=bom_places(line.need),
                mpns=[mpn_ref(item) for item in line.items],
                problems=[
                    HealthProblem(topic=one.topic, level=one.level, text=one.text)
                    for one in line.problems
                ],
            )
            for line in found.problem_lines
        ],
    )


@router.get("/pcb-revisions/{uuid:revision_id}/health", response=BomHealth)
def get_board_health(request: Request, revision_id: UUID) -> BomHealth:
    require(request.user, Privilege.PRODUCT_VIEW)
    require(request.user, Privilege.PART_VIEW)
    return _health(health.bom_health(needs_of([Board(find_revision(revision_id))])))


@router.get("/products/{uuid:product_id}/health", response=BomHealth)
def get_product_health(request: Request, product_id: UUID) -> BomHealth:
    require(request.user, Privilege.PRODUCT_VIEW)
    require(request.user, Privilege.PART_VIEW)
    return _health(health.bom_health(product_needs(get(Product, pk=product_id))))


# --- Sustaining ------------------------------------------------------------


class ChecksDue(BaseModel):
    mpns: int


@router.get("/sustaining/checks-due", response=ChecksDue)
def count_checks_due(request: Request) -> ChecksDue:
    """MPNs whose status nobody checked for a year."""
    require(request.user, Privilege.PART_VIEW)
    return ChecksDue(mpns=sustaining.count_checks_due())


class RiskyPart(BaseModel):
    kpn: str
    description: str
    active: int  # approved MPNs that are still made
    ending: int  # approved MPNs that are being discontinued
    used: bool | None  # in any product; nothing if this person may not see products
    needed_by: list[ProductRef]  # products that are still made


def _parts(ids: Sequence[UUID]) -> dict[UUID, Part]:
    return Part.objects.select_related("shown").in_bulk(ids)


@router.get("/sustaining/parts-at-risk", response=Page[RiskyPart])
def list_parts_at_risk(request: Request, query: Query[PageQuery]) -> Page[RiskyPart]:
    """Parts with a discontinued MPN. Those with the fewest active ones come first."""
    require(request.user, Privilege.PART_VIEW)
    used: dict[UUID, UsedPart] | None = None
    if request.user.may(Privilege.PRODUCT_VIEW):
        used = {row.id: row for row in sustaining.all_used_parts().parts}

    def show(rows: list[sustaining.PartAtRisk]) -> list[RiskyPart]:
        parts, found = _parts([row.id for row in rows]), []
        for row in rows:
            part, use = parts[row.id], used.get(row.id) if used is not None else None
            found.append(
                RiskyPart(
                    kpn=part.kpn,
                    description=part.shown.description,
                    active=row.active,
                    ending=row.ending,
                    used=None if used is None else use is not None,
                    needed_by=[product_ref(one) for one in (use.needed_by if use else [])],
                )
            )
        return found

    return page_of(sustaining.parts_at_risk(), query, show)


class PartWithoutMpn(BaseModel):
    kpn: str
    description: str
    proposed: list[MpnRef]  # waiting for approval
    needed_by: list[ProductRef]


@router.get("/sustaining/parts-without-mpn", response=Page[PartWithoutMpn])
def list_parts_without_mpn(request: Request, query: Query[PageQuery]) -> Page[PartWithoutMpn]:
    """Parts of current products that cannot be bought, because no MPN is approved."""
    require(request.user, Privilege.PART_VIEW)
    require(request.user, Privilege.PRODUCT_VIEW)

    def show(rows: list[UsedPart]) -> list[PartWithoutMpn]:
        ids = [row.id for row in rows]
        parts, proposed = _parts(ids), proposed_mpns(ids)
        return [
            PartWithoutMpn(
                kpn=row.kpn,
                description=parts[row.id].shown.description,
                proposed=[mpn_ref(item) for item in proposed.get(row.id, [])],
                needed_by=[product_ref(one) for one in row.needed_by],
            )
            for row in rows
        ]

    return page_of(sustaining.parts_without_mpn(sustaining.all_used_parts()), query, show)
