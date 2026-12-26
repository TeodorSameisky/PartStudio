"""Tools about products, PCBs, BOMs and what they cost."""

from collections.abc import Iterable

from pydantic import Field

from partstudio.core.errors import Invalid, Missing
from partstudio.core.text import plain
from partstudio.domain.parts.avl import approved_mpns, proposed_mpns
from partstudio.domain.parts.models import Part
from partstudio.domain.parts.queries import values_for
from partstudio.domain.pricing.cost import CostLine, calculate
from partstudio.domain.pricing.purchases import newest_purchases
from partstudio.domain.products import queries
from partstudio.domain.products.bom import KnownLine, count_problems, known_lines, look_up
from partstudio.domain.products.bom_file import read_bom
from partstudio.domain.products.comparison import LineChange, compare_pcb
from partstudio.domain.products.models import (
    BomLine,
    Pcb,
    PcbFileKind,
    PcbRevision,
    Product,
    ProductPart,
    ProductPcb,
)
from partstudio.domain.products.usage import (
    Board,
    OnPcb,
    Place,
    boards_of,
    current_revision,
    needs_of,
    where_used,
)
from partstudio.insights.health import HealthLevel, HealthLine, bom_health
from partstudio.insights.used_parts import BestPrices, UsedPart, best_prices, used_parts
from partstudio.interfaces import links
from partstudio.interfaces.mcp.facts import (
    address,
    board_facts,
    day,
    descriptions,
    edit_version,
    find_categories,
    find_pcb,
    find_products,
    find_revision,
    mpn_facts,
    one_of,
    part_line,
    pieces,
    price_facts,
    warning_facts,
)
from partstudio.interfaces.mcp.registry import (
    MOST_ROWS,
    Arguments,
    Facts,
    FileText,
    Paged,
    Text,
    page,
    tool,
)
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

Units = Field(
    100,
    ge=1,
    le=9_999_999,
    description="How many of each product or board are built, for the price breaks.",
)


# --- Lists -----------------------------------------------------------------


class ListProducts(Paged):
    query: Text = Field("", description="Part of the name, description or a tag.")


@tool("List products", Privilege.PRODUCT_VIEW)
def list_products(user: User, wanted: ListProducts) -> Facts:
    """List products with lifecycle, tags, their PCBs in the current revision, and parts that
    are not on a PCB, such as heatsinks and enclosures."""

    def show(rows: list[Product]) -> list[Facts]:
        boards = {product.pk: list[Facts]() for product in rows}
        for use in ProductPcb.objects.filter(product__in=rows).select_related("pcb__current__pcb"):
            boards[use.product_id].append(board_facts(current_revision(use.pcb), use.quantity))
        others = {product.pk: list[Facts]() for product in rows}
        for part in ProductPart.objects.filter(product__in=rows).select_related("part__shown"):
            others[part.product_id].append(part_line(part))
        return [
            {
                "name": product.name,
                "description": product.description,
                "lifecycle": product.get_lifecycle_display(),
                "tags": [tag.name for tag in product.tags.all()],
                "pcbs": boards[product.pk],
                "other_parts": others[product.pk],
                "page": address(links.product(product.pk)),
            }
            for product in rows
        ]

    return page(queries.find_products(query=wanted.query.strip()), wanted, show)


class ListPcbs(Paged):
    query: Text = Field("", description="Part of the name or description.")


@tool("List PCBs", Privilege.PRODUCT_VIEW)
def list_pcbs(user: User, wanted: ListPcbs) -> Facts:
    """List PCBs with their repository, all revisions, and the products they are in.

    Also PCBs that no product uses yet. "in_products" gives the pieces in one product.
    """

    def show(rows: list[Pcb]) -> list[Facts]:
        return [
            {
                "name": pcb.name,
                "description": pcb.description,
                "repository": pcb.repository_url or None,
                "in_products": {use.product.name: use.quantity for use in pcb.uses.all()},
                "revisions": [
                    {
                        "revision": revision.name,
                        "state": State(revision.state).label,
                        "released": day(revision.decided_at) if revision.is_approved else None,
                        "what_is_new": revision.notes,
                        "tag_or_commit": revision.repository_ref,
                        "page": address(links.pcb_revision(revision.pk)),
                    }
                    for revision in pcb.revisions.all()
                    if revision.state != State.DISCARDED
                ],
                "page": address(links.pcb(pcb.pk)),
            }
            for pcb in rows
        ]

    found = queries.find_pcbs(query=wanted.query.strip())
    return page(found.prefetch_related("revisions", "uses__product"), wanted, show)


# --- Revisions and BOMs ----------------------------------------------------


class GetPcbRevision(Arguments):
    pcb: Text = Field(description="Name of the PCB.")
    revision: Text = Field("", description="Without it, the one that is built now.")


@tool("Get a PCB revision", Privilege.PRODUCT_VIEW)
def get_pcb_revision(user: User, wanted: GetPcbRevision) -> Facts:
    """One revision of a PCB: its state, what is new, the names of its manufacturing files, and
    how many BOM lines have a problem. get_bom has the lines."""
    return revision_facts(user, find_revision(find_pcb(wanted.pcb), wanted.revision))


def revision_facts(user: User, revision: PcbRevision) -> Facts:
    """Also the answer when a tool has changed the revision."""
    lines = known_lines(revision)
    facts: Facts = {
        "pcb": revision.pcb.name,
        "revision": revision.name,
        "state": State(revision.state).label,
        "is_built_now": revision.pcb.current_id == revision.pk,
        "released": day(revision.decided_at) if revision.is_approved else None,
        "what_is_new": revision.notes,
        "tag_or_commit": revision.repository_ref,
        "bom_file": revision.bom_name or None,
        "bom_lines": len(lines),
        "bom_lines_not_fitted": revision.not_fitted,
        "bom_problems": _problems(lines),
        "manufacturing_files": [
            {"kind": PcbFileKind(file.kind).label, "name": file.name}
            for file in revision.files.all()
        ],
        "page": address(links.pcb_revision(revision.pk)),
    }
    if user.may(Privilege.PRODUCT_EDIT) and revision.is_open:
        facts["edit_version"] = edit_version(revision)
    return facts


def _problems(lines: Iterable[KnownLine]) -> dict[str, int]:
    return {problem.label: number for problem, number in count_problems(lines)}


def _line_facts(user: User, line: KnownLine) -> Facts:
    """A BOM line with what PartStudio knows about its part now."""
    replaced_by = line.part.replaced_by if line.part else None
    facts: Facts = {
        "kpn": line.kpn or None,
        "description": line.description,
        "quantity_on_pcb": plain(line.quantity),
        "references": line.designators,
        "problem": line.problem.label if line.problem else None,
        "replaced_by": replaced_by.kpn if replaced_by else None,
    }
    if user.may(Privilege.PART_VIEW):
        facts["mpns"] = [
            {
                "manufacturer": use.manufacturer_part.manufacturer.name,
                "mpn": use.manufacturer_part.mpn,
                "status": use.manufacturer_part.get_status_display(),
                "restriction": use.restriction,
            }
            for use in line.uses
        ]
    return facts


BOM_FILE = (
    "The BOM as CSV text, just as the EDA tool wrote it. It needs a heading with a column KPN and "
    "one for the quantity or the references. Example: KPN,Qty,Reference,Description,DNP"
)


class CheckBomFile(Paged):
    bom_csv: FileText = Field(min_length=1, description=BOM_FILE)
    only_problems: bool = Field(True, description="false: also the lines without a problem.")


@tool("Check a BOM file", Privilege.PRODUCT_VIEW)
def check_bom_file(user: User, wanted: CheckBomFile) -> Facts:
    """Check a BOM before anybody uploads it: does every line have a known part number that is
    approved, has an approved MPN and can still be bought? Nothing is saved.

    For the BOM of a revision that is in PartStudio already, call get_bom or check_bom_health.
    """
    bom = read_bom(wanted.bom_csv.encode())
    lines = look_up(bom.lines)
    shown = [line for line in lines if line.problem] if wanted.only_problems else lines
    return {
        "lines": len(lines),
        "lines_not_fitted": bom.not_fitted,
        "problems": _problems(lines),
        **page(shown, wanted, lambda rows: [_line_facts(user, line) for line in rows]),
    }


class ComparePcbRevisions(Paged):
    pcb: Text = Field(description="Name of the PCB.")
    revision: Text = Field("", description="The newer revision. Without it, the newest release.")
    compare_with: Text = Field(
        "", description="The older revision. Without it, the release before."
    )


@tool("Compare PCB revisions", Privilege.PRODUCT_VIEW)
def compare_pcb_revisions(user: User, wanted: ComparePcbRevisions) -> Facts:
    """What changed between two revisions of a PCB: BOM lines that were added, changed or
    deleted, and the manufacturing files. Only differences are listed.

    In changed_files, before or after is null if that revision does not have the file.
    """
    pcb = find_pcb(wanted.pcb)
    new = find_revision(pcb, wanted.revision)
    old = find_revision(pcb, wanted.compare_with) if wanted.compare_with.strip() else None
    if old == new:
        raise Invalid("Give two different revisions.")
    found = compare_pcb(new, old)
    if found is None:
        raise Missing(f"{new} has no release before it. Give compare_with.")
    sections = {"added": found.bom.added, "changed": found.bom.changed}
    sections["deleted"] = found.bom.deleted
    lines = [(change, line) for change, rows in sections.items() for line in rows]
    return {
        "pcb": pcb.name,
        "from_revision": found.base.name,
        "to_revision": new.name,
        "what_is_new": new.notes,
        "tag_or_commit": {"before": found.base.repository_ref, "after": new.repository_ref},
        "changed_files": [
            {
                "kind": PcbFileKind(one.kind).label,
                "before": one.before,
                "after": one.after,
                "only_the_content_is_new": one.same_name,
            }
            for one in found.files
        ],
        "bom_lines_unchanged": found.bom.unchanged,
        **page(lines, wanted, lambda rows: [_change(change, line) for change, line in rows]),
    }


def _change(change: str, line: LineChange) -> Facts:
    entry: Facts = {
        "change": change,
        "kpn": line.kpn or None,
        "description": line.description,
        "quantity_before": plain(line.before) if line.before is not None else "0",
        "quantity_after": plain(line.after) if line.after is not None else "0",
    }
    if change == "changed":
        entry["references_added"] = line.new_references
        entry["references_removed"] = line.old_references
    else:
        entry["references"] = line.references
    return entry


class OneBom(Paged):
    product: Text = Field("", description="Name of a product, for all its PCBs.")
    pcb: Text = Field("", description="Name of a single PCB instead.")
    revision: Text = Field(
        "", description="Revision of that PCB. Without it, the one that is built now."
    )


def _boards(wanted: OneBom) -> tuple[str, list[Board], list[ProductPart]]:
    """What is asked for: its name, the boards, and parts that are not on a PCB."""
    one_of(wanted.product, wanted.pcb)
    if wanted.product.strip():
        (product,) = find_products([wanted.product])
        others = product.parts.select_related("part__shown")
        return product.name, boards_of(product), list(others)
    revision = find_revision(find_pcb(wanted.pcb), wanted.revision)
    return str(revision), [Board(revision)], []


@tool("Get a BOM", Privilege.PRODUCT_VIEW)
def get_bom(user: User, wanted: OneBom) -> Facts:
    """The BOM lines of a product or of one PCB revision, with references, the MPNs that may be
    mounted now, and what is wrong with a line.

    "other_parts" are in the product but not on a PCB, such as a heatsink or an enclosure.
    """
    title, boards, others = _boards(wanted)
    lines = [(board, line) for board in boards for line in board.revision.lines.all()]

    def show(rows: list[tuple[Board, BomLine]]) -> list[Facts]:
        known = look_up(line for _, line in rows)
        return [
            {"pcb": board.revision.pcb.name, **_line_facts(user, line)}
            for (board, _), line in zip(rows, known, strict=True)
        ]

    return {
        "bom_of": title,
        "pcbs": [board_facts(board.revision, board.quantity) for board in boards],
        "other_parts": [part_line(use) for use in others],
        **page(lines, wanted, show),
    }


# --- Parts in products -----------------------------------------------------


class PartsInProducts(Paged):
    categories: list[Text] = Field(
        default_factory=list,
        max_length=50,
        description="Codes or names of categories, for example connectors. Empty means all.",
    )
    query: Text = Field(
        "",
        description="Words. Each has to be part of the KPN, the description or an MPN of the part.",
    )
    products: list[Text] = Field(
        default_factory=list,
        max_length=50,
        description="Names of products. Empty means all that are not discontinued.",
    )
    include_discontinued: bool = Field(False, description="Also count discontinued products.")
    units: int = Units


@tool("Parts used in products", Privilege.PART_VIEW, Privilege.PRODUCT_VIEW)
def parts_in_products(user: User, wanted: PartsInProducts) -> Facts:
    """List every part used in the products: quantity in each product, approved MPNs,
    datasheets and, if allowed, the best current price.

    Use this for questions such as "all connectors in our products". The quantities are
    already added up over all PCBs of a product and its parts that are not on a PCB. A price
    is for building the given number of every listed product. "could_be_missing"
    names what the list cannot know about; always tell the user about it, and about
    discontinued products that were left out. "counted_from_drafts" names PCBs that were never
    released: their parts are in the quantities, but can still change.
    """
    chosen, left_out = find_products(wanted.products), list[str]()
    if not wanted.products and not wanted.include_discontinued:
        left_out = [product.name for product in chosen if product.is_discontinued]
        chosen = [product for product in chosen if not product.is_discontinued]
    found = used_parts(chosen, categories=find_categories(wanted.categories), query=wanted.query)
    prices: BestPrices | None = None

    def show(rows: list[UsedPart]) -> list[Facts]:
        nonlocal prices
        if user.may(Privilege.COST_VIEW):
            prices = best_prices(user, rows, wanted.units)
        ids = [row.id for row in rows]
        parts = Part.objects.select_related("shown", "category", "replaced_by").in_bulk(ids)
        values = values_for(parts.values())
        names = {
            one.pk: one.name
            for category in {part.category for part in parts.values()}
            for one in category.parameters.all()
        }
        items, waiting = approved_mpns(ids), proposed_mpns(ids)
        return [
            {
                "kpn": row.kpn,
                "description": parts[row.id].shown.description,
                "category": str(parts[row.id].category),
                **warning_facts(parts[row.id]),
                "values": {names[key]: text for key, text in values[row.id].items()},
                "quantity_in_one": pieces(row.inside),
                "mpns": [mpn_facts(item) for item in items.get(row.id, [])],
                "mpns_waiting_for_approval": [str(item) for item in waiting.get(row.id, [])],
                "page": address(links.part(row.kpn)),
                **(
                    {"price": price_facts(prices.by_kpn.get(row.kpn), prices.currency)}
                    if prices
                    else {}
                ),
            }
            for row in rows
        ]

    rows = page(found.parts, wanted, show)
    may_see_prices = user.may(Privilege.COST_VIEW)
    return {
        "products_checked": [product.name for product in found.products],
        "discontinued_left_out": left_out,
        "counted_from_drafts": [f"{revision} in {product}" for product, revision in found.drafts],
        "prices": f"for {wanted.units} of every product" if may_see_prices else "not allowed",
        **rows,
        "could_be_missing": {
            "bom_lines_without_known_part": [
                {
                    "kpn": row.kpn or None,
                    "description": row.description,
                    "products": [product.name for product in row.products],
                }
                for row in found.unknown[:MOST_ROWS]
            ],
            "bom_lines_without_known_part_total": len(found.unknown),
            "products_without_bom": [product.name for product in found.without_bom],
            "currencies_without_exchange_rate": prices.no_rate if prices else [],
        },
    }


class WhereIsUsed(Paged):
    kpn: Text = Field(description="For example 1102-001.")


@tool("Where a part is used", Privilege.PRODUCT_VIEW)
def where_is_used(user: User, wanted: WhereIsUsed) -> Facts:
    """The PCBs and products that use an internal part, current uses first.

    A draft names the same products as the release it will replace, so do not add them up.
    "directly_in_products" counts pieces that are not on a PCB. "discontinued" names the
    products that are no longer made.
    """
    kpn = wanted.kpn.strip()
    part = Part.objects.filter(kpn__iexact=kpn).first()
    found = where_used(part.kpn if part else kpn)
    if not found.on_pcbs and not found.directly and not part:
        raise Missing(f"There is no part {kpn}, and no BOM contains it.")

    def show(rows: list[OnPcb]) -> list[Facts]:
        return [
            {
                **board_facts(row.revision),
                "pieces": plain(row.quantity),
                "references": row.designators,
                "current": not row.replaced,
                "products": pieces(row.products),
            }
            for row in rows
        ]

    products = {use.product for row in found.on_pcbs for use in row.products}
    products |= {use.product for use in found.directly}
    return {
        "kpn": kpn,
        "directly_in_products": pieces(found.directly),
        "discontinued": sorted(product.name for product in products if product.is_discontinued),
        **page(found.on_pcbs, wanted, show),
    }


# --- Cost and health -------------------------------------------------------


class BomCost(OneBom):
    units: int = Units


@tool("BOM cost", Privilege.PRODUCT_VIEW, Privilege.COST_VIEW)
def bom_cost(user: User, wanted: BomCost) -> Facts:
    """What the parts of a product or PCB cost, from the cheapest usable price of each line.

    Bare PCBs, assembly and testing are not included. Lines without a price come first and
    are missing in the total. "last_paid" is what the EMS was really paid for an assembled
    board; it is empty if no purchase was entered.
    """
    title, boards, others = _boards(wanted)
    cost = calculate(user, needs_of(boards, others), wanted.units)
    total = cost.total_for(wanted.units)
    paid = newest_purchases(user, [board.revision for board in boards])
    if wanted.revision.strip():  # then another revision does not say anything
        paid = [one for one in paid if one.revision == boards[0].revision]

    def show(rows: list[CostLine]) -> list[Facts]:
        text_of = descriptions((line.need.kpn, line.need.description) for line in rows)
        return [
            {
                "kpn": line.need.kpn or None,
                "description": text_of(line.need.kpn, line.need.description),
                "needed": plain(line.need.quantity * wanted.units),
                "total": f"{line.best.total:.2f}" if line.best else None,
                "price": price_facts(line.best, cost.currency),
                "problem": None if line.best else _no_price(line),
            }
            for line in rows
        ]

    return {
        "cost_of": title,
        "units": wanted.units,
        "currency": cost.currency,
        "parts_for_one": f"{total.each:.2f}",
        "parts_in_total": f"{total.total:.2f}",
        "lines_without_price": total.missing,
        "lines_with_expired_offer": cost.expired,
        "currencies_without_exchange_rate": cost.no_rate,
        "last_paid": [
            {
                "pcb": one.revision.pcb.name,
                "revision": one.revision.name,
                "price_for_one_board": plain(one.price),
                "currency": one.currency,
                "boards_bought": one.quantity,
                "ems": one.supplier,
                "ordered": day(one.ordered_on),
            }
            for one in paid
        ],
        **page(cost.lines, wanted, show),
    }


def _no_price(line: CostLine) -> str:
    if not line.need.kpn:
        return "No part number"
    return "No price" if line.part else "Unknown part number"


def _place(place: Place) -> str:
    return f"{place.revision}: {place.references}" if place.references else str(place.revision)


@tool("BOM health", Privilege.PRODUCT_VIEW, Privilege.PART_VIEW)
def check_bom_health(user: User, wanted: OneBom) -> Facts:
    """Risks in a BOM: single source, RoHS, obsolete parts, missing MPNs. Worst parts first."""
    title, boards, others = _boards(wanted)
    health = bom_health(needs_of(boards, others))

    def show(rows: list[HealthLine]) -> list[Facts]:
        return [
            {
                "kpn": line.need.kpn or None,
                "description": line.description,
                "places": [] if line.part else [_place(one) for one in line.need.places],
                "problems": [
                    {"severe": one.level == HealthLevel.PROBLEM, "text": one.text}
                    for one in line.problems
                ],
            }
            for line in rows
        ]

    return {
        "health_of": title,
        "parts_checked": len(health.lines),
        "checks": {
            one.topic.label: {
                "problems": one.problems,
                "warnings": one.warnings,
                "not_checked": one.unknown,
            }
            for one in health.summaries
        },
        **page(health.problem_lines, wanted, show),
    }
