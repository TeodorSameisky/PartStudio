"""Tools about parts (KPN) and manufacturer parts (MPN)."""

from collections import defaultdict
from typing import Literal

from django.db.models import Q
from pydantic import Field

from partstudio.core.errors import Conflict, Invalid
from partstudio.domain.cad.catalogue import offered
from partstudio.domain.manufacturers.models import ENDING, ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.manufacturers.queries import find_mpns
from partstudio.domain.parts.avl import listed_uses, proposed_mpns
from partstudio.domain.parts.models import (
    Category,
    MpnUse,
    Organisation,
    Part,
    PartRevision,
)
from partstudio.domain.parts.parameters import missing_values, value_rows
from partstudio.domain.parts.queries import (
    PartStatus,
    find_parts,
    number_of_parts,
    values_for,
)
from partstudio.domain.parts.revisions import editable_revision
from partstudio.domain.pricing.distributors import get_prices
from partstudio.insights import sustaining
from partstudio.insights.used_parts import UsedPart
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import (
    address,
    by_parameter,
    day,
    distributor_prices,
    edit_version,
    find_category,
    find_mpn,
    find_organisation,
    find_part,
    mpn_facts,
    offers_of,
    parameters_by_name,
    pieces,
    prices_of,
    warning_facts,
)
from partstudio.interfaces.mcp.library import cad_facts
from partstudio.interfaces.mcp.registry import (
    MOST_ROWS,
    Arguments,
    Effect,
    Facts,
    Paged,
    Text,
    page,
    tool,
)
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State
from partstudio.platform.reviews.workflow import workflow_of

_KPN = "For example 1102-001."


@tool("List categories", Privilege.PART_VIEW)
def list_categories(user: User, wanted: Arguments) -> Facts:
    """List all part categories, such as resistors or connectors, with their parameters. Parts
    need a value for each required one. "organisations" give the parts their numbers."""
    counted = Category.objects.annotate(size=number_of_parts()).order_by("code")
    return {
        "rows": [
            {
                "code": category.code,
                "name": category.name,
                "description": category.description,
                "parts": category.size,
                "parameters": [
                    {
                        "name": one.name,
                        "kind": one.kind,
                        "unit": one.unit,
                        "choices": one.choices,
                        "required": one.required,
                    }
                    for one in category.parameters.all()
                    if one.active
                ],
                "accepts_new_parts": category.active,
            }
            for category in counted.prefetch_related("parameters")
        ],
        "organisations": [
            {
                "name": organisation.name,
                "issues_numbers": bool(organisation.pattern),
                "takes_existing_numbers": organisation.takes_existing,
            }
            for organisation in Organisation.objects.all()
        ],
    }


# --- Parts -----------------------------------------------------------------


class SearchParts(Paged):
    query: Text = Field(
        "",
        description="Words. Each has to be part of the KPN, the description or an MPN of the part.",
    )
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
    status: PartStatus | None = Field(
        None,
        description=(
            "Only parts that are approved, that have an open draft or a revision in review, that "
            "should not be used any more, or that were discarded before their first approval."
        ),
    )
    in_kicad: bool | None = Field(
        None,
        description=(
            "true: only parts that KiCad offers. false: only parts that it does not offer, "
            "because the part or its symbol is not approved."
        ),
    )


@tool("Search parts", Privilege.PART_VIEW)
def search_parts(user: User, wanted: SearchParts) -> Facts:
    """Search internal parts (KPN) by words, category and parameter values.

    Shows the approved revision of each part, or the latest one if none is approved. Discarded
    parts are only listed for that status, or if the query is the whole KPN.
    """
    category = find_category(wanted.category) if wanted.category.strip() else None
    if wanted.values and category is None:
        raise Invalid("Give the category to filter by parameters.")
    parameters = [one for one in category.parameters.all() if one.active] if category else []
    with parameters_by_name(category):
        parts = find_parts(
            query=wanted.query.strip(),
            status=wanted.status or "",
            category=category,
            organisation=find_organisation(wanted.organisation)
            if wanted.organisation.strip()
            else None,
            values=by_parameter(category, wanted.values) if category else {},
        )
    if wanted.in_kicad is not None:
        known = Q(pk__in=offered().values("pk"))
        parts = parts.filter(known if wanted.in_kicad else ~known)

    def show(rows: list[Part]) -> list[Facts]:
        values = values_for(rows)
        return [
            {
                "kpn": part.kpn,
                "description": part.shown.description,
                "category": str(part.category),
                "organisation": part.organisation.name,
                "approved": part.current_id is not None,
                "discarded": part.is_discarded,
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
    """Everything about one internal part: values, MPNs with datasheets, symbol and footprint, and
    prices.

    The values are those of the approved revision. "newer_revision" is a change of it that is not
    approved yet. An MPN is approved on its own (mpn_approval) and then for this part.
    decided_with_revision names the part revision whose review also decides about the MPN.
    "still_without" names what most parts have and this one does not. It can be sent for approval
    like that, but the user should know.

    "in_kicad" is what KiCad gets for the part, for whoever draws a schematic. None: KiCad does
    not offer it. distributor_prices are only those fetched recently. None there does not mean
    that no distributor sells the MPN; fetch_distributor_prices asks them, if you have this tool.
    """
    return part_facts(user, find_part(wanted.kpn))


def part_facts(user: User, part: Part) -> Facts:
    """Also the answer when a tool has changed the part."""
    shown, uses = part.shown, list(listed_uses(part))
    editable = editable_revision(part)
    prices = prices_of(user, [use.manufacturer_part for use in uses])
    cad = cad_facts(user, part)
    chosen = cad["open_change"] or cad["approved"] or {}
    facts: Facts = {
        "kpn": part.kpn,
        "category": str(part.category),
        "organisation": part.organisation.name,
        "description": shown.description,
        "revision": shown.number,
        "state": State(shown.state).label,
        **warning_facts(part),
        "why_do_not_use": part.do_not_use_reason or None,
        "values": _values(shown),
        "notes": shown.notes,
        "required_values_missing": [one.name for one in missing_values(editable)],
        "still_without": [
            *([] if uses else ["MPN"]),
            *(kind for kind in ("symbol", "footprint") if not chosen.get(kind)),
        ],
        "newer_revision": {
            "revision": editable.number,
            "state": State(editable.state).label,
            "reason": editable.change_reason,
            "description": editable.description,
            "values": _values(editable),
            "notes": editable.notes,
        }
        if editable != shown
        else None,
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
        "cad_data": cad,
        "offers_for_the_part": offers_of(user, [part])(part),
        "page": address(links.part(part.kpn)),
    }
    if user.may(Privilege.PART_DRAFT):
        facts["edit_version"] = edit_version(editable)
    return facts


def _values(revision: PartRevision) -> dict[str, str]:
    return {row.parameter.name: row.shown for row in value_rows(revision) if row.shown}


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
    approval: Literal["draft", "in_review", "approved", "discarded"] | None = Field(
        None, description="Only MPNs in this state. Without it, all except discarded ones."
    )
    check_due: bool = Field(
        False, description="Only MPNs whose status nobody has checked for a year."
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
    distributor sells the MPN; fetch_distributor_prices asks them, if you have this tool.
    """
    items = find_mpns(
        query=wanted.query.strip(),
        state=wanted.approval or "",
        status=wanted.status or "",
        rohs=wanted.rohs or "",
        custom_made=wanted.custom_made,
        due=wanted.check_due,
    )
    writes = user.may(Privilege.SOURCE_DRAFT)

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
                **({"edit_version": edit_version(item)} if writes and item.is_open else {}),
                **prices(item),
            }
            for item in rows
        ]

    return page(items, wanted, show)


class FetchDistributorPrices(Arguments):
    manufacturer: Text
    mpn: Text
    again: bool = Field(
        False, description="Also ask the distributors whose prices were fetched recently."
    )


@tool(
    "Fetch distributor prices",
    Privilege.PART_VIEW,
    Privilege.COST_VIEW,
    effect=Effect.ASKS_OTHERS,
)
def fetch_distributor_prices(user: User, wanted: FetchDistributorPrices) -> Facts:
    """Ask the connected distributors now for price, stock and packaging of one MPN.

    Use it for single MPNs, not for whole BOMs: bom_cost and search_mpns already have the prices
    that were fetched recently, and every call uses up a quota that all people share. A distributor
    in "without_answer" may still sell the MPN.
    """
    item = find_mpn(wanted.manufacturer, wanted.mpn)
    if item.custom_made:
        raise Conflict("This MPN is made to our specification, so no distributor sells it.")
    answers = get_prices(user, item, ask="all" if wanted.again else "missing")
    if not answers:
        raise Conflict("No distributor is connected. An administrator can change that.")
    return {
        **mpn_facts(item),
        "asked": [answer.provider.name for answer in answers if not answer.error],
        "without_answer": {
            answer.provider.name: answer.error for answer in answers if answer.error
        },
        "distributor_prices": distributor_prices(answers),
    }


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
