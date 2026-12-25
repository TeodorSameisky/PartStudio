"""Tools about parts (KPN) and manufacturer parts (MPN)."""

from collections import defaultdict

from django.db.models import Count
from pydantic import Field

from partstudio.core.errors import Invalid, Missing
from partstudio.domain.manufacturers.models import ENDING, ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.manufacturers.queries import find_mpns
from partstudio.domain.parts.avl import listed_uses, proposed_mpns
from partstudio.domain.parts.models import Category, MpnUse, Parameter, Part, PartRevision
from partstudio.domain.parts.parameters import field_of, value_rows
from partstudio.domain.parts.queries import find_parts, values_for
from partstudio.domain.parts.revisions import open_revision
from partstudio.insights import sustaining
from partstudio.insights.used_parts import UsedPart
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import (
    address,
    day,
    find_categories,
    find_organisation,
    mpn_facts,
    offers_of,
    pieces,
    prices_of,
    warning_facts,
)
from partstudio.interfaces.mcp.registry import MOST_ROWS, Arguments, Facts, Paged, Text, page, tool
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.workflow import workflow_of

_KPN = "For example 1102-001."


@tool("List categories", Privilege.PART_VIEW)
def list_categories(user: User, wanted: Arguments) -> Facts:
    """List all part categories, such as resistors or connectors, with their parameters."""
    counted = Category.objects.annotate(size=Count("parts")).order_by("code")
    return {
        "rows": [
            {
                "code": category.code,
                "name": category.name,
                "description": category.description,
                "parts": category.size,
                "parameters": [
                    {"name": one.name, "kind": one.kind, "unit": one.unit, "choices": one.choices}
                    for one in category.parameters.all()
                    if one.active
                ],
            }
            for category in counted.prefetch_related("parameters")
        ]
    }


# --- Parts -----------------------------------------------------------------


class SearchParts(Paged):
    query: Text = Field("", description="Part of a KPN or description.")
    category: Text = Field(
        "", description="Code or name of one category. Needed to filter by values."
    )
    organisation: Text = Field(
        "", description="Name of the organisation that numbered the parts, if there are several."
    )
    values: dict[Text, Text] = Field(
        default_factory=dict,
        max_length=50,
        description=(
            "Parameter name to value. Numbers accept 10k, 1k..10k, <=1 or >50 in the unit of the "
            'parameter. Example: {"Resistance": "1k..10k"}'
        ),
    )


@tool("Search parts", Privilege.PART_VIEW)
def search_parts(user: User, wanted: SearchParts) -> Facts:
    """Search internal parts (KPN) by text, category and parameter values.
    To find the part for a manufacturer part number, call search_mpns.

    Shows the approved revision of each part, or the latest one if none is approved.
    """
    category, parameters = None, list[Parameter]()
    if wanted.category.strip():
        found = find_categories([wanted.category])
        if len(found) > 1:
            raise Invalid(f"Choose one of: {', '.join(map(str, found))}.")
        category = found[0]
        parameters = list(category.parameters.filter(active=True))
    elif wanted.values:
        raise Invalid("Give the category to filter by parameters.")
    by_name = {one.name.casefold(): one for one in parameters}
    conditions = {}
    for name, value in wanted.values.items():
        parameter = by_name.get(name.strip().casefold())
        if parameter is None:
            names = ", ".join(one.name for one in parameters) or "none"
            raise Invalid(f"There is no parameter “{name}”. Possible: {names}.")
        conditions[parameter.pk] = value
    organisation = find_organisation(wanted.organisation) if wanted.organisation.strip() else None
    try:
        parts = find_parts(
            query=wanted.query.strip(),
            category=category,
            organisation=organisation,
            values=conditions,
        )
    except Invalid as error:
        names_of = {field_of(one.pk): one.name for one in parameters}
        texts = [f"{names_of[key]}: {found[0]}" for key, found in error.fields.items()]
        raise Invalid(" ".join(texts)) from error

    def show(rows: list[Part]) -> list[Facts]:
        values = values_for(rows)
        return [
            {
                "kpn": part.kpn,
                "description": part.shown.description,
                "category": str(part.category),
                "organisation": part.organisation.name,
                "approved": part.current_id is not None,
                **warning_facts(part),
                "values": {
                    one.name: values[part.pk][one.pk]
                    for one in parameters
                    if one.pk in values[part.pk]
                },
                "page": address(links.part(part.kpn)),
            }
            for part in rows
        ]

    return page(parts, wanted, show)


class GetPart(Arguments):
    kpn: Text = Field(description=_KPN)


@tool("Get a part", Privilege.PART_VIEW)
def get_part(user: User, wanted: GetPart) -> Facts:
    """Everything about one internal part: values, MPNs with datasheets, and prices.

    An MPN is approved on its own (mpn_approval) and then for this part. decided_with_revision
    names the part revision whose review also decides about the MPN.

    distributor_prices are only those fetched recently. None there does not mean that no
    distributor sells the MPN; its page fetches them.
    """
    parts = Part.objects.select_related("category", "organisation", "shown", "replaced_by")
    part = parts.filter(kpn__iexact=wanted.kpn.strip()).first()
    if part is None:
        raise Missing(f"There is no part {wanted.kpn}.")
    shown, uses = part.shown, list(listed_uses(part))
    opened = open_revision(part)
    prices = prices_of(user, [use.manufacturer_part for use in uses])
    return {
        "kpn": part.kpn,
        "category": str(part.category),
        "organisation": part.organisation.name,
        "description": shown.description,
        "revision": shown.number,
        "state": State(shown.state).label,
        **warning_facts(part),
        "why_do_not_use": part.do_not_use_reason or None,
        "newer_revision_open": opened is not None and opened != shown,
        "values": {row.parameter.name: row.shown for row in value_rows(shown) if row.shown},
        "notes": shown.notes,
        "mpns": [
            {
                **mpn_facts(use.manufacturer_part),
                "mpn_approval": State(use.manufacturer_part.state).label,
                "approval_for_this_part": State(use.state).label,
                "decided_with_revision": _decided_with(use),
                "restriction": use.restriction,
                **prices(use.manufacturer_part),
            }
            for use in uses
        ],
        "offers_for_the_part": offers_of(user, [part])(part),
        "page": address(links.part(part.kpn)),
    }


def _decided_with(use: MpnUse) -> int | None:
    revision = workflow_of(use).belongs_to(use)
    return revision.number if isinstance(revision, PartRevision) else None


# --- MPNs ------------------------------------------------------------------


class SearchMpns(Paged):
    query: Text = Field("", description="Part of the MPN, the manufacturer or the description.")
    status: MpnStatus | None = Field(None, description="Only MPNs with this status.")
    rohs: Rohs | None = Field(None, description="Only MPNs with this RoHS state.")
    custom_made: bool | None = Field(
        None, description="true: only made to our specification. false: only standard parts."
    )
    limit: int = Field(20, ge=1, le=50, description="Most rows to return.")


@tool("Search MPNs", Privilege.PART_VIEW)
def search_mpns(user: User, wanted: SearchMpns) -> Facts:
    """Search manufacturer parts, with status, RoHS, datasheet, prices and the KPNs using them.
    nrnd means not recommended for new designs, last_buy means last time buy.

    An MPN is approved on its own (mpn_approval) and then again for each part that may use it
    (approved_for_parts, waiting_for_parts).

    Custom made means made to our specification, so distributors do not sell it.
    distributor_prices are only those fetched recently. None there does not mean that no
    distributor sells the MPN; its page fetches them.
    """
    items = find_mpns(
        query=wanted.query.strip(),
        status=wanted.status or "",
        rohs=wanted.rohs or "",
        custom_made=wanted.custom_made,
    )

    def show(rows: list[ManufacturerPart]) -> list[Facts]:
        prices, used = prices_of(user, rows), defaultdict[object, list[str]](list)
        listed = [State.IN_REVIEW, State.APPROVED]
        uses = MpnUse.objects.filter(manufacturer_part__in=rows, state__in=listed)
        uses = uses.order_by("part__kpn")
        for pk, state, kpn in uses.values_list("manufacturer_part", "state", "part__kpn"):
            used[pk, state].append(kpn)
        return [
            {
                **mpn_facts(item),
                "description": item.description,
                "mpn_approval": State(item.state).label,
                "last_buy_date": day(item.last_buy_date),
                "status_checked": day(item.checked_at),
                "approved_for_parts": used[item.pk, State.APPROVED],
                "waiting_for_parts": used[item.pk, State.IN_REVIEW],
                **prices(item),
            }
            for item in rows
        ]

    return page(items, wanted, show)


# --- Risks -----------------------------------------------------------------


def _needed_by(part: UsedPart | None) -> Facts:
    inside = part.inside if part else []
    return {
        "products": pieces(use for use in inside if not use.product.is_discontinued),
        "discontinued_products": [
            use.product.name for use in inside if use.product.is_discontinued
        ],
    }


@tool("Parts at risk", Privilege.PART_VIEW, Privilege.PRODUCT_VIEW)
def parts_at_risk(user: User, wanted: Paged) -> Facts:
    """Internal parts with an approved MPN that is obsolete, not recommended for new designs
    or in last time buy, and the products that need them. Parts without an active MPN come first.

    "parts_without_approved_mpn" are used in products but cannot be bought at all, so always
    report them too. MPNs whose status is unknown are not in either list; search_mpns finds
    them. The quantity is for one product. Discontinued products are named separately.
    """
    found = sustaining.all_used_parts()
    used = {part.id: part for part in found.parts}

    def show(rows: list[sustaining.PartAtRisk]) -> list[Facts]:
        ids = [row.id for row in rows]
        parts = Part.objects.select_related("shown").in_bulk(ids)
        items = defaultdict[object, list[ManufacturerPart]](list)
        uses = MpnUse.objects.filter(part__in=ids, state=State.APPROVED)
        for use in uses.select_related("manufacturer_part__manufacturer"):
            items[use.part_id].append(use.manufacturer_part)
        return [
            {
                "kpn": parts[row.id].kpn,
                "description": parts[row.id].shown.description,
                "active_mpns_left": row.active,
                "mpns": [
                    {
                        **mpn_facts(item),
                        "being_discontinued": item.status in ENDING,
                        "last_buy_date": day(item.last_buy_date),
                    }
                    for item in items[row.id]
                ],
                **_needed_by(used.get(row.id)),
                "page": address(links.part(parts[row.id].kpn)),
            }
            for row in rows
        ]

    without = sustaining.parts_without_mpn(found)
    listed = without[:MOST_ROWS]
    ids = [part.id for part in listed]
    texts = dict(Part.objects.filter(pk__in=ids).values_list("pk", "shown__description"))
    waiting = proposed_mpns(ids)
    return {
        **page(sustaining.parts_at_risk(), wanted, show),
        "parts_without_approved_mpn": [
            {
                "kpn": part.kpn,
                "description": texts[part.id],
                "mpns_waiting_for_approval": [str(item) for item in waiting.get(part.id, [])],
                **_needed_by(part),
            }
            for part in listed
        ],
        "parts_without_approved_mpn_total": len(without),
        "bom_lines_without_known_part_total": len(found.unknown),
    }
