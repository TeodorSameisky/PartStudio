"""What an AI client can ask. Every tool only reads, and checks privileges on every call."""

import inspect
from collections import defaultdict
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from accounts.privileges import Privilege
from accounts.services import require
from costs.calculate import SOURCES, calculate, lines_of
from costs.services import offers_for
from parts import parameters
from parts.models import Category, ParameterValue, Part, PartRevision
from parts.search import find_parts, search, with_values
from products.health import bom_health
from products.models import Pcb, PcbRevision, Product, ProductPart, ProductPcb
from products.parts_list import plain, used_parts
from products.search import name_has
from products.usage import built_with, directly_in, where_used, with_parts
from sources.models import ApprovedSource, ManufacturerPart, match_key

MOST_ROWS = 200


class UnknownTool(Exception):
    pass


class NotPossible(Exception):
    """The message goes to the client, so that it can correct its request."""


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    needs: tuple
    schema: dict
    run: object


TOOLS = {}


def text(description, **more):
    return {"type": "string", "maxLength": 200, "description": description, **more}


def whole(description, default, most):
    return {
        "type": "integer",
        "minimum": 0 if default == 0 else 1,
        "maximum": most,
        "default": default,
        "description": description,
    }


def texts(description):
    return {
        "type": "array",
        "items": {"type": "string", "maxLength": 200},
        "maxItems": 50,
        "description": description,
    }


LIMIT = whole("Most rows to return.", 50, MOST_ROWS)
OFFSET = whole("Rows to skip, from next_offset of the last answer.", 0, 1_000_000)
UNITS = whole("How many of each product or board are built, for the price breaks.", 100, 9_999_999)


def tool(title, *needs, required=(), **properties):
    def add(function):
        schema = {"type": "object", "properties": properties, "additionalProperties": False}
        if required:
            schema["required"] = list(required)
        description = inspect.cleandoc(function.__doc__)
        name = function.__name__
        TOOLS[name] = Tool(name, title, description, needs, schema, function)
        return function

    return add


def describe(user):
    """The tools this connection can use."""
    return [
        {
            "name": item.name,
            "title": item.title,
            "description": item.description,
            "inputSchema": item.schema,
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        }
        for item in TOOLS.values()
        if {privilege.value for privilege in item.needs} <= user.privileges
    ]


def call(user, name, arguments):
    item = TOOLS.get(name) if isinstance(name, str) else None
    if item is None:
        raise UnknownTool
    try:
        for privilege in item.needs:
            require(user, privilege)
    except PermissionDenied:
        labels = " and ".join(f"“{privilege.label}”" for privilege in item.needs)
        raise NotPossible(f"This connection needs the privilege {labels}.") from None
    return item.run(user, **_checked(item.schema, arguments))


def _checked(schema, arguments):
    if not isinstance(arguments, dict):
        raise NotPossible("The arguments must be an object.")
    known = schema["properties"]
    if extra := set(arguments) - set(known):
        raise NotPossible(f"Unknown arguments: {', '.join(sorted(extra))[:200]}.")
    if missing := set(schema.get("required", ())) - set(arguments):
        raise NotPossible(f"Missing arguments: {', '.join(sorted(missing))}.")
    values = {name: rule["default"] for name, rule in known.items() if "default" in rule}
    for name, value in arguments.items():
        if value is not None:
            _check(name, value, known[name])
            values[name] = value
    return values


def _check(name, value, rule):
    kind = rule["type"]
    if kind == "string":
        if not isinstance(value, str) or len(value) > rule["maxLength"] or "\0" in value:
            raise NotPossible(f"{name} must be a text of at most {rule['maxLength']} characters.")
        if "enum" in rule and value not in rule["enum"]:
            raise NotPossible(f"{name} must be one of: {', '.join(rule['enum'])}.")
    elif kind == "integer":
        fits = isinstance(value, int) and not isinstance(value, bool)
        if not fits or not rule["minimum"] <= value <= rule["maximum"]:
            raise NotPossible(f"{name} must be from {rule['minimum']} to {rule['maximum']}.")
    elif kind == "array":
        if not isinstance(value, list) or len(value) > rule["maxItems"]:
            raise NotPossible(f"{name} must be a list of at most {rule['maxItems']} texts.")
        for entry in value:
            _check(name, entry, rule["items"])
    elif kind == "object":
        if not isinstance(value, dict) or len(value) > 50:
            raise NotPossible(f"{name} must be an object.")
        for key, entry in value.items():
            _check(f"{name}.{key[:60]}", entry, rule["additionalProperties"])


# --- Shared pieces of the answers -------------------------------------------


def link(name, *args):
    return settings.BASE_URL + reverse(name, args=args)


def page(rows, limit, offset, show):
    """One page of a list or queryset, with where to go on."""
    total = len(rows) if isinstance(rows, list) else rows.count()
    answer = {"total": total, "rows": show(rows[offset : offset + limit])}
    if offset + limit < total:
        answer["next_offset"] = offset + limit
    return answer


def mpn_facts(item):
    return {
        "manufacturer": item.manufacturer.name,
        "mpn": item.mpn,
        "status": item.get_status_display(),
        "rohs": item.get_rohs_display(),
        "custom_made": item.custom_made,
        "datasheet": item.datasheet_url or None,
        "page": link("mpn_detail", item.pk),
    }


def price_facts(choice, currency):
    if choice is None:
        return None
    offer = choice.offer
    return {
        "price_for_one": f"{choice.price:.6f}".rstrip("0").rstrip("."),
        "currency": currency,
        "at_quantity": plain(choice.amount),
        "supplier": offer.supplier,
        "source": SOURCES[offer.source],
        "offer_date": offer.quote.quoted_on.isoformat() if offer.quote else None,
        "valid_until": (
            offer.quote.valid_until.isoformat() if offer.quote and offer.quote.valid_until else None
        ),
        "expired": offer.expired,
    }


def offer_facts(user, target):
    rows = offers_for(user, target)
    if rows is None:
        return "This connection may not see prices."
    return [
        {
            "supplier": row["quote"].supplier,
            "source": row["quote"].get_kind_display(),
            "date": row["quote"].quoted_on.isoformat(),
            "expired": row["quote"].expired,
            "replaced_by_newer": row["replaced"],
            "currency": row["quote"].currency,
            "price_from_quantity": {str(p.quantity): p.shown for p in row["breaks"]},
        }
        for row in rows
    ]


def find_categories(names):
    """Categories by code or by part of the name."""
    every, found = list(Category.objects.all()), {}
    for name in names:
        wanted = name.strip().casefold()
        exact = [c for c in every if wanted in (c.code, c.name.casefold())]
        match = exact or [c for c in every if wanted and wanted in c.name.casefold()]
        if not match:
            raise NotPossible(f"There is no category “{name}”. Call list_categories.")
        found |= {category.pk: category for category in match}
    return list(found.values())


def find_products(names):
    products = Product.objects.prefetch_related("tags")
    if not names:
        return list(products)
    found = []
    for name in names:
        product = products.filter(name__iexact=name.strip()).first()
        if product is None:
            raise NotPossible(f"There is no product “{name}”. Call list_products.")
        found.append(product)
    return list(dict.fromkeys(found))


def find_boards(product, pcb, revision):
    """What to calculate or check: (title, [(PCB revision, pieces)], parts not on a PCB)."""
    if bool(product) == bool(pcb):
        raise NotPossible("Give either product or pcb.")
    if product:
        item = find_products([product])[0]
        uses = built_with(item.pcbs.all())
        boards = [(use.revision, use.quantity) for use in uses]
        return item.name, boards, with_parts(item.parts.all())
    board = Pcb.objects.filter(name__iexact=pcb.strip()).first()
    if board is None:
        raise NotPossible(f"There is no PCB “{pcb}”. Call list_products.")
    revisions = board.revisions.select_related("pcb")
    if revision:
        chosen = revisions.filter(name__iexact=revision.strip()).first()
    else:
        released = revisions.filter(state=PcbRevision.State.RELEASED).order_by("-released_at")
        chosen = released.first() or revisions.first()
    if chosen is None:
        names = ", ".join(revisions.values_list("name", flat=True)) or "none"
        raise NotPossible(f"This revision does not exist. {board} has: {names}.")
    return str(chosen), [(chosen, 1)], []


def board_facts(revision, number=1):
    return {
        "pcb": revision.pcb.name,
        "revision": revision.name,
        "state": revision.get_state_display(),
        "pieces": number,
        "page": link("pcb_revision", revision.pk),
    }


def part_line(use):
    return {
        "kpn": use.part.kpn,
        "description": use.part.shown_description,
        "quantity": use.amount,
    }


BOARD = {
    "product": text("Name of a product, for all its PCBs."),
    "pcb": text("Name of a single PCB instead."),
    "revision": text("Revision of that PCB. Without it, the newest release."),
}


# --- The tools --------------------------------------------------------------


@tool("List categories", Privilege.PART_VIEW)
def list_categories(user):
    """List all part categories, such as resistors or connectors, with their parameters."""
    rows = []
    for category in Category.objects.prefetch_related("parameters"):
        active = [p for p in category.parameters.all() if p.active]
        rows.append(
            {
                "code": category.code,
                "name": category.name,
                "description": category.description,
                "parts": category.parts.count(),
                "parameters": [
                    {"name": p.name, "kind": p.kind, "unit": p.unit, "choices": p.choices}
                    for p in active
                ],
            }
        )
    return {"rows": rows}


@tool(
    "Search parts",
    Privilege.PART_VIEW,
    query=text("Part of a KPN or description."),
    category=text("Code or name of one category. Needed for values."),
    values={
        "type": "object",
        "additionalProperties": {"type": "string", "maxLength": 200},
        "description": (
            "Parameter name to value. Numbers accept 10k, 1k..10k, <=1 or >50 in the unit of "
            'the parameter. Example: {"Resistance": "1k..10k"}'
        ),
    },
    limit=LIMIT,
    offset=OFFSET,
)
def search_parts(user, limit, offset, query="", category="", values=None):
    """Search internal parts (KPN) by text, category and parameter values.

    Shows the approved revision of each part, or the latest one if none is approved."""
    filters = []
    if category:
        found = find_categories([category])
        if len(found) > 1:
            raise NotPossible(f"Choose one of: {', '.join(map(str, found))}.")
        fields = {p.name.casefold(): p for p in found[0].parameters.filter(active=True)}
        wanted = {"q": query}
        for name, value in (values or {}).items():
            if name.strip().casefold() not in fields:
                names = ", ".join(p.name for p in fields.values()) or "none"
                raise NotPossible(f"There is no parameter “{name}”. Possible: {names}.")
            wanted[fields[name.strip().casefold()].field_name] = value
        parts, filters, _ = search(found[0], wanted)
        for item in filters:
            if item.error:
                raise NotPossible(f"{item.parameter.name}: {item.error}")
    elif values:
        raise NotPossible("Give the category to filter by parameters.")
    else:
        parts = find_parts(query=query.strip())

    def show(rows):
        rows = list(rows)
        with_values(rows, filters)
        return [
            {
                "kpn": part.kpn,
                "description": part.shown_description,
                "category": str(part.category),
                "approved": part.current_id is not None,
                "values": {
                    item.parameter.name: value
                    for item, value in zip(filters, part.columns, strict=True)
                    if value
                },
                "page": link("part_detail", part.kpn),
            }
            for part in rows
        ]

    return page(parts, limit, offset, show)


@tool("Get a part", Privilege.PART_VIEW, required=["kpn"], kpn=text("For example 1102-001."))
def get_part(user, kpn):
    """Everything about one internal part: values, MPNs with datasheets, and offers."""
    part = Part.objects.select_related("category", "current").filter(kpn=kpn.strip()).first()
    if part is None:
        raise NotPossible(f"There is no part {kpn}.")
    revision = part.current or part.revisions.first()
    links = part.sources.filter(state__in=ApprovedSource.OPEN)
    return {
        "kpn": part.kpn,
        "category": str(part.category),
        "description": revision.description,
        "revision": revision.revision,
        "state": revision.get_state_display(),
        "newer_revision_open": part.revisions.filter(state__in=PartRevision.OPEN)
        .exclude(pk=revision.pk)
        .exists(),
        "values": {name: value for name, value, _ in parameters.rows(revision) if value},
        "notes": revision.notes,
        "mpns": [
            {
                **mpn_facts(item.manufacturer_part),
                "approval": item.get_state_display(),
                "restriction": item.restriction,
            }
            for item in links.select_related("manufacturer_part__manufacturer")
        ],
        "offers": offer_facts(user, part),
        "page": link("part_detail", part.kpn),
    }


@tool(
    "Find an MPN",
    Privilege.PART_VIEW,
    required=["mpn"],
    mpn=text("Whole or first part of a manufacturer part number."),
    limit=whole("Most rows to return.", 10, 50),
    offset=OFFSET,
)
def find_mpn(user, mpn, limit, offset):
    """Find manufacturer parts with status, RoHS, datasheet, offers and the KPNs using them.
    Custom made means made to our specification, so distributors do not sell it."""
    key = match_key(mpn)
    if not key:
        raise NotPossible("Enter letters or digits.")
    items = ManufacturerPart.objects.filter(key__startswith=key).select_related("manufacturer")

    def show(rows):
        return [
            {
                **mpn_facts(item),
                "description": item.description,
                "approval": item.get_state_display(),
                "last_buy_date": item.last_buy_date.isoformat() if item.last_buy_date else None,
                "status_checked": item.checked_at.date().isoformat() if item.checked_at else None,
                "approved_for": list(
                    item.uses.filter(state=ApprovedSource.State.APPROVED).values_list(
                        "part__kpn", flat=True
                    )
                ),
                "offers": offer_facts(user, item),
            }
            for item in rows
        ]

    return page(items, limit, offset, show)


@tool(
    "List products",
    Privilege.PRODUCT_VIEW,
    query=text("Part of the name, description or a tag."),
    limit=LIMIT,
    offset=OFFSET,
)
def list_products(user, limit, offset, query=""):
    """List products with lifecycle, tags, their PCBs in the current revision, and parts that
    are not on a PCB, such as heatsinks and enclosures."""
    products = Product.objects.prefetch_related("tags")
    if query.strip():
        products = products.filter(name_has(query.strip()))

    def show(rows):
        boards = defaultdict(list)
        for use in built_with(ProductPcb.objects.filter(product__in=rows)):
            boards[use.product_id].append(board_facts(use.revision, use.quantity))
        others = defaultdict(list)
        for use in with_parts(ProductPart.objects.filter(product__in=rows)):
            others[use.product_id].append(part_line(use))
        return [
            {
                "name": product.name,
                "description": product.description,
                "lifecycle": product.get_lifecycle_display(),
                "tags": [tag.name for tag in product.tags.all()],
                "pcbs": boards[product.pk],
                "other_parts": others[product.pk],
                "page": link("product_detail", product.pk),
            }
            for product in rows
        ]

    return page(products, limit, offset, show)


@tool("Get a BOM", Privilege.PRODUCT_VIEW, limit=LIMIT, offset=OFFSET, **BOARD)
def get_bom(user, limit, offset, product="", pcb="", revision=""):
    """The BOM lines of a product or of one PCB revision, with references.

    "other_parts" are in the product but not on a PCB, such as a heatsink or an enclosure."""
    title, boards, others = find_boards(product, pcb, revision)
    lines = [
        {
            "pcb": board.pcb.name,
            "kpn": line.kpn or None,
            "description": line.description,
            "quantity_on_pcb": line.amount,
            "references": line.designators,
        }
        for board, _ in boards
        for line in board.lines.all()
    ]
    return {
        "bom_of": title,
        "pcbs": [board_facts(board, number) for board, number in boards],
        "other_parts": [part_line(use) for use in others],
        **page(lines, limit, offset, list),
    }


@tool(
    "Parts used in products",
    Privilege.PART_VIEW,
    Privilege.PRODUCT_VIEW,
    categories=texts("Codes or names of categories, for example connectors. Empty means all."),
    query=text("Words that the KPN or description must contain."),
    products=texts("Names of products. Empty means all products."),
    units=UNITS,
    limit=LIMIT,
    offset=OFFSET,
)
def parts_in_products(user, units, limit, offset, categories=(), query="", products=()):
    """List every part used in the products: quantity in each product, approved MPNs,
    datasheets and, if allowed, the best current price.

    Use this for questions such as "all connectors in our products". The quantities are
    already added up over all PCBs of a product and its parts that are not on a PCB. A price
    is for building the given number of every listed product. "could_be_missing"
    names what the list cannot know about; always tell the user about it."""
    may_see_prices = Privilege.COST_VIEW in user.privileges
    found = used_parts(
        find_products(products),
        categories=find_categories(categories),
        query=query,
        units=units,
        prices=may_see_prices,
    )

    def show(rows):
        values = defaultdict(dict)
        shown = ParameterValue.objects.filter(revision__in=[row.part.shown_id for row in rows])
        for value in shown.select_related("parameter"):
            values[value.revision_id][value.parameter.name] = value.shown
        answer = []
        for row in rows:
            entry = {
                "kpn": row.part.kpn,
                "description": row.part.shown_description,
                "category": str(row.part.category),
                "values": values[row.part.shown_id],
                "quantity_in_one": {str(product): amount for product, amount in row.in_products},
                "mpns": [mpn_facts(item) for item in row.items],
                "page": link("part_detail", row.part.kpn),
            }
            if may_see_prices:
                entry["price"] = price_facts(row.price, found.currency)
            answer.append(entry)
        return answer

    unknown = [
        {"kpn": kpn or None, "description": text, "products": [str(p) for p in products]}
        for kpn, text, products in found.unknown
    ]
    return {
        "products_checked": [product.name for product in found.products],
        "prices": f"for {units} of every product" if may_see_prices else "not allowed",
        **page(found.rows, limit, offset, show),
        "could_be_missing": {
            "bom_lines_without_known_part": unknown[:MOST_ROWS],
            "bom_lines_without_known_part_total": len(unknown),
            "products_without_bom": [product.name for product in found.no_bom],
            "not_released": [f"{revision} in {product}" for product, revision in found.drafts],
            "currencies_without_exchange_rate": found.no_rate,
        },
    }


@tool(
    "Where a part is used",
    Privilege.PRODUCT_VIEW,
    required=["kpn"],
    kpn=text("For example 1102-001."),
    limit=LIMIT,
    offset=OFFSET,
)
def where_is_used(user, kpn, limit, offset):
    """The PCBs and products that use an internal part, current uses first.

    A draft names the same products as the release it will replace, so do not add them up.
    "directly_in_products" counts pieces that are not on a PCB. "discontinued" names the
    products that are no longer made.
    """

    def show(rows):
        return [
            {
                **board_facts(line.revision),
                "pieces": line.amount,
                "references": line.designators,
                "current": line.current,
                "products": {product.name: amount for product, amount in line.products},
            }
            for line in rows
        ]

    kpn = kpn.strip()
    lines, direct = where_used(kpn), directly_in(kpn)
    products = {product for product, _ in direct}
    products |= {product for line in lines for product, _ in line.products}
    return {
        "kpn": kpn,
        "directly_in_products": {product.name: amount for product, amount in direct},
        "discontinued": sorted(product.name for product in products if product.is_discontinued),
        **page(lines, limit, offset, show),
    }


@tool(
    "BOM cost",
    Privilege.PRODUCT_VIEW,
    Privilege.COST_VIEW,
    units=UNITS,
    limit=LIMIT,
    offset=OFFSET,
    **BOARD,
)
def bom_cost(user, units, limit, offset, product="", pcb="", revision=""):
    """What the parts of a product or PCB cost, from the cheapest usable price of each line.

    Bare PCBs, assembly and testing are not included. Lines without a price come first and
    are missing in the total."""
    title, boards, others = find_boards(product, pcb, revision)
    cost = calculate(lines_of(boards, others), units)

    def show(rows):
        return [
            {
                "kpn": line.kpn or None,
                "description": line.description,
                "needed": plain(line.quantity * units),
                "total": line.best.shown_total if line.best else None,
                "price": price_facts(line.best, cost.currency),
                "problem": None if line.best else line.missing,
            }
            for line in rows
        ]

    return {
        "cost_of": title,
        "units": units,
        "currency": cost.currency,
        "parts_for_one": cost.total.shown_each,
        "parts_in_total": cost.total.shown_total,
        "lines_without_price": cost.total.missing,
        "lines_with_expired_offer": cost.expired,
        "currencies_without_exchange_rate": cost.no_rate,
        **page(cost.lines, limit, offset, show),
    }


@tool(
    "BOM health",
    Privilege.PRODUCT_VIEW,
    Privilege.PART_VIEW,
    limit=LIMIT,
    offset=OFFSET,
    **BOARD,
)
def check_bom_health(user, limit, offset, product="", pcb="", revision=""):
    """Risks in a BOM: single source, RoHS, obsolete parts, missing MPNs. Worst parts first."""
    title, boards, others = find_boards(product, pcb, revision)
    health = bom_health(boards, others)

    def show(rows):
        return [
            {
                "kpn": line.kpn or None,
                "description": line.description,
                "problems": [
                    {"severe": problem.level == "bad", "text": problem.text}
                    for problem in line.problems
                ],
            }
            for line in rows
        ]

    return {
        "health_of": title,
        "parts_checked": len(health.lines),
        "checks": {
            check.name: {
                "problems": check.bad,
                "warnings": check.warn,
                "not_checked": check.unknown,
            }
            for check in health.checks
        },
        **page(health.problem_lines, limit, offset, show),
    }
