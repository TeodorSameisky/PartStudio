"""What an AI client can ask. Every tool only reads, and checks privileges on every call."""

import inspect
from collections import defaultdict
from dataclasses import dataclass

from django.conf import settings
from django.db.models import Q
from django.urls import reverse

from accounts.models import User
from accounts.privileges import Privilege
from costs.calculate import SOURCES, calculate, lines_of
from costs.models import Purchase
from costs.services import offers_by, offers_for
from parts import parameters
from parts.models import Category, ParameterValue, Part, PartRevision
from parts.search import find_parts, search, with_values
from prices.services import kept_prices
from products.avl import count_problems, with_approved_mpns
from products.health import bom_health
from products.models import Pcb, PcbRevision, Product, ProductPart, ProductPcb
from products.parts_list import add_details, add_prices, plain, used_parts, without_mpn
from products.search import name_has
from products.usage import built_with, directly_in, where_used, with_parts
from reviews import services as reviews
from reviews.compare import compare_part, compare_pcb
from reviews.views import home, place
from sources.models import ENDING, ApprovedSource, ManufacturerPart, Rohs, Status
from sources.search import find_mpns, waiting_mpns
from sources.services import decided_with, mpns_of
from sources.services import parts_at_risk as risks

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
    either: tuple = ()  # one of these is enough, besides what it needs

    def open_to(self, user):
        return {right.value for right in self.needs} <= user.privileges and (
            not self.either or any(right.value in user.privileges for right in self.either)
        )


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


def yes_no(description, **more):
    return {"type": "boolean", "description": description, **more}


LIMIT = whole("Most rows to return.", 50, MOST_ROWS)
OFFSET = whole("Rows to skip, from next_offset of the last answer.", 0, 1_000_000)
UNITS = whole("How many of each product or board are built, for the price breaks.", 100, 9_999_999)


def tool(title, *needs, required=(), either=(), **properties):
    def add(function):
        schema = {"type": "object", "properties": properties, "additionalProperties": False}
        if required:
            schema["required"] = list(required)
        description = inspect.cleandoc(function.__doc__)
        name = function.__name__
        TOOLS[name] = Tool(name, title, description, needs, schema, function, either)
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
        if item.open_to(user)
    ]


def call(user, name, arguments):
    item = TOOLS.get(name) if isinstance(name, str) else None
    if item is None:
        raise UnknownTool
    if not item.open_to(user):
        rights, word = (item.needs, "and") if item.needs else (item.either, "or")
        labels = f" {word} ".join(f"“{right.label}”" for right in rights)
        raise NotPossible(f"This connection needs the privilege {labels}.")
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
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise NotPossible(f"{name} must be true or false.")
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


NO_PRICES = "This connection may not see prices."


def offer_facts(rows):
    if rows is None:
        return NO_PRICES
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


def distributor_facts(answers):
    return [
        {
            "distributor": answer.provider.name,
            "seller": offer.get("seller") or None,
            "order_number": offer.get("sku"),
            "stock": offer.get("stock"),
            "currency": offer["currency"],
            "price_from_quantity": {str(quantity): price for quantity, price in offer["breaks"]},
            "fetched": answer.fetched_at.isoformat(timespec="minutes"),
        }
        for answer in answers
        for offer in answer.offers
    ]


def mpn_prices(user, items):
    """A function that gives the offers and distributor prices of each of these MPNs."""
    offers = offers_by(user, items)
    if offers is None:
        return lambda item: {"offers": NO_PRICES}
    kept = kept_prices(user, items)
    return lambda item: {
        "offers": offer_facts(offers.get(item.pk, [])),
        "distributor_prices": distributor_facts(kept.get(item.pk, [])),
    }


def described(lines):
    """The descriptions of BOM lines. The part's own is used where the BOM file has none."""
    empty = {line.kpn for line in lines if line.kpn and not line.description}
    own = {part.kpn: part.shown_description for part in find_parts().filter(kpn__in=empty)}
    return lambda line: line.description or own.get(line.kpn, "")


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
    chosen = find_revision(find_pcb(pcb), revision)
    return str(chosen), [(chosen, 1)], []


def find_pcb(name):
    board = Pcb.objects.filter(name__iexact=name.strip()).first()
    if board is None:
        raise NotPossible(f"There is no PCB “{name}”. Call list_pcbs.")
    return board


def find_revision(board, name=""):
    """The revision with this name, or the newest release, or the latest draft."""
    revisions = board.revisions.filter(state__in=PcbRevision.KEPT).select_related("pcb")
    if name:
        chosen = revisions.filter(name__iexact=name.strip()).first()
    else:
        released = revisions.filter(state=PcbRevision.State.RELEASED).order_by("-released_at")
        chosen = released.first() or revisions.first()
    if chosen is None:
        names = ", ".join(revisions.values_list("name", flat=True)) or "none"
        raise NotPossible(f"This revision does not exist. {board} has: {names}.")
    return chosen


def board_facts(revision, number=1):
    return {
        "pcb": revision.pcb.name,
        "revision": revision.name,
        "state": revision.get_state_display(),
        "pieces": number,
        "page": link("pcb_revision", revision.pk),
    }


def use_facts(part):
    return {
        "do_not_use": part.do_not_use,
        "replaced_by": part.replaced_by.kpn if part.replaced_by else None,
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
    To find the part for a manufacturer part number, call search_mpns.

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
                **use_facts(part),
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
    """Everything about one internal part: values, MPNs with datasheets, and prices.

    An MPN is approved on its own (mpn_approval) and then for this part. decided_with_revision
    names the part revision whose review also decides about the MPN.

    distributor_prices are only those fetched recently. None there does not mean that no
    distributor sells the MPN; its page fetches them."""
    part = Part.objects.select_related("category", "current").filter(kpn=kpn.strip()).first()
    if part is None:
        raise NotPossible(f"There is no part {kpn}.")
    revision = part.current or part.revisions.first()
    links = part.sources.filter(state__in=ApprovedSource.OPEN)
    links = list(links.select_related("manufacturer_part__manufacturer"))
    prices = mpn_prices(user, [item.manufacturer_part for item in links])
    return {
        "kpn": part.kpn,
        "category": str(part.category),
        "description": revision.description,
        "revision": revision.revision,
        "state": revision.get_state_display(),
        **use_facts(part),
        "why_do_not_use": part.do_not_use_reason or None,
        "newer_revision_open": part.revisions.filter(state__in=PartRevision.OPEN)
        .exclude(pk=revision.pk)
        .exists(),
        "values": {name: value for name, value, _ in parameters.rows(revision) if value},
        "notes": revision.notes,
        "mpns": [
            {
                **mpn_facts(item.manufacturer_part),
                "mpn_approval": item.manufacturer_part.get_state_display(),
                "approval_for_this_part": item.get_state_display(),
                "decided_with_revision": getattr(decided_with(item), "revision", None),
                "restriction": item.restriction,
                **prices(item.manufacturer_part),
            }
            for item in links
        ],
        "offers_for_the_part": offer_facts(offers_for(user, part)),
        "page": link("part_detail", part.kpn),
    }


@tool(
    "Search MPNs",
    Privilege.PART_VIEW,
    query=text("Part of the MPN, the manufacturer or the description."),
    status=text("Only MPNs with this status.", enum=Status.values),
    rohs=text("Only MPNs with this RoHS state.", enum=Rohs.values),
    custom_made=yes_no("true: only made to our specification. false: only standard parts."),
    limit=whole("Most rows to return.", 20, 50),
    offset=OFFSET,
)
def search_mpns(user, limit, offset, query="", status="", rohs="", custom_made=None):
    """Search manufacturer parts, with status, RoHS, datasheet, prices and the KPNs using them.
    nrnd means not recommended for new designs, last_buy means last time buy.

    An MPN is approved on its own (mpn_approval) and then again for each part that may use it
    (approved_for_parts, waiting_for_parts).

    Custom made means made to our specification, so distributors do not sell it.
    distributor_prices are only those fetched recently. None there does not mean that no
    distributor sells the MPN; its page fetches them."""
    items = find_mpns(query=query.strip(), status=status, rohs=rohs, custom_made=custom_made)

    def show(rows):
        rows = list(rows)
        prices = mpn_prices(user, rows)
        used = defaultdict(list)
        uses = ApprovedSource.objects.filter(
            manufacturer_part__in=rows, state__in=ApprovedSource.OPEN
        ).order_by("part__kpn")
        for pk, state, kpn in uses.values_list("manufacturer_part", "state", "part__kpn"):
            used[pk, state].append(kpn)
        return [
            {
                **mpn_facts(item),
                "description": item.description,
                "mpn_approval": item.get_state_display(),
                "last_buy_date": item.last_buy_date.isoformat() if item.last_buy_date else None,
                "status_checked": item.checked_at.date().isoformat() if item.checked_at else None,
                "approved_for_parts": used[item.pk, ApprovedSource.State.APPROVED],
                "waiting_for_parts": used[item.pk, ApprovedSource.State.PROPOSED],
                **prices(item),
            }
            for item in rows
        ]

    return page(items, limit, offset, show)


@tool("Parts at risk", Privilege.PART_VIEW, Privilege.PRODUCT_VIEW, limit=LIMIT, offset=OFFSET)
def parts_at_risk(user, limit, offset):
    """Internal parts with an approved MPN that is obsolete, not recommended for new designs
    or in last time buy, and the products that need them. Parts without an active MPN come first.

    "parts_without_approved_mpn" are used in products but cannot be bought at all, so always
    report them too. MPNs whose status is unknown are not in either list; search_mpns finds
    them. The quantity is for one product. Discontinued products are named separately."""
    found = used_parts(find_products([]))
    used = {row.pk: row for row in found.rows}

    def needed_by(row):
        products = row.in_products if row else []
        return {
            "products": {p.name: n for p, n in products if not p.is_discontinued},
            "discontinued_products": [p.name for p, _ in products if p.is_discontinued],
        }

    def show(rows):
        rows = list(rows)
        known = find_parts().in_bulk([part.pk for part in rows])
        links = defaultdict(list)
        for use in ApprovedSource.objects.filter(
            part__in=rows, state=ApprovedSource.State.APPROVED
        ).select_related("manufacturer_part__manufacturer"):
            links[use.part_id].append(use.manufacturer_part)
        answer = []
        for part in rows:
            answer.append(
                {
                    "kpn": part.kpn,
                    "description": known[part.pk].shown_description,
                    "active_mpns_left": part.active,
                    "mpns": [
                        {
                            **mpn_facts(item),
                            "being_discontinued": item.status in ENDING,
                            "last_buy_date": (
                                item.last_buy_date.isoformat() if item.last_buy_date else None
                            ),
                        }
                        for item in links[part.pk]
                    ],
                    **needed_by(used.get(part.pk)),
                    "page": link("part_detail", part.kpn),
                }
            )
        return answer

    without = without_mpn(found)
    listed = without[:MOST_ROWS]
    add_details(listed)
    waiting = waiting_mpns([row.pk for row in listed])
    return {
        **page(risks(), limit, offset, show),
        "parts_without_approved_mpn": [
            {
                "kpn": row.part.kpn,
                "description": row.part.shown_description,
                "mpns_waiting_for_approval": [str(item) for item in waiting[row.part.pk]],
                **needed_by(row),
            }
            for row in listed
        ],
        "parts_without_approved_mpn_total": len(without),
        "bom_lines_without_known_part_total": len(found.unknown),
    }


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


@tool(
    "List PCBs",
    Privilege.PRODUCT_VIEW,
    query=text("Part of the name or description."),
    limit=LIMIT,
    offset=OFFSET,
)
def list_pcbs(user, limit, offset, query=""):
    """List PCBs with their repository, all revisions, and the products they are in.

    Also PCBs that no product uses yet. "in_products" gives the pieces in one product."""
    boards = Pcb.objects.prefetch_related("revisions", "uses__product")
    if query.strip():
        boards = boards.filter(
            Q(name__icontains=query.strip()) | Q(description__icontains=query.strip())
        )

    def show(rows):
        return [
            {
                "name": board.name,
                "description": board.description,
                "repository": board.repository_url or None,
                "in_products": {use.product.name: use.quantity for use in board.uses.all()},
                "revisions": [
                    {
                        "revision": revision.name,
                        "state": revision.get_state_display(),
                        "released": (
                            revision.released_at.date().isoformat()
                            if revision.released_at
                            else None
                        ),
                        "what_is_new": revision.notes,
                        "tag_or_commit": revision.repository_ref,
                        "page": link("pcb_revision", revision.pk),
                    }
                    for revision in board.revisions.all()
                    if not revision.is_discarded
                ],
                "page": link("pcb_detail", board.pk),
            }
            for board in rows
        ]

    return page(boards, limit, offset, show)


@tool(
    "Compare PCB revisions",
    Privilege.PRODUCT_VIEW,
    required=["pcb"],
    pcb=text("Name of the PCB."),
    revision=text("The newer revision. Without it, the newest release."),
    compare_with=text("The older revision. Without it, the release before."),
    limit=LIMIT,
    offset=OFFSET,
)
def compare_pcb_revisions(user, pcb, limit, offset, revision="", compare_with=""):
    """What changed between two revisions of a PCB: BOM lines that were added, changed or
    deleted, manufacturing files, and the tag or commit. Only differences are listed.

    In other_changes, before or after is null if that revision does not have the file."""
    board = find_pcb(pcb)
    new = find_revision(board, revision)
    old = find_revision(board, compare_with) if compare_with.strip() else None
    if old == new:
        raise NotPossible("Give two different revisions.")
    found = compare_pcb(new, old)
    if found is None:
        raise NotPossible(f"{new} has no release before it. Give compare_with.")
    text_of = described([line for _, _, rows in found.bom.sections for line in rows])
    lines = []
    for title, _, rows in found.bom.sections:
        for line in rows:
            entry = {
                "change": title.lower(),
                "kpn": line.kpn or None,
                "description": text_of(line),
                "quantity_before": line.before or "0",
                "quantity_after": line.after or "0",
            }
            if line.references:
                entry["references"] = line.references
            else:
                entry["references_added"] = line.new_references
                entry["references_removed"] = line.old_references
            lines.append(entry)
    return {
        "pcb": board.name,
        "from_revision": found.name,
        "to_revision": new.name,
        "what_is_new": new.notes,
        "other_changes": [
            {"what": row.name, "before": row.before, "after": row.after, "note": row.note}
            for group in found.groups
            for row in group.changed
        ],
        "bom_lines_unchanged": found.bom.unchanged,
        **page(lines, limit, offset, list),
    }


@tool("Get a BOM", Privilege.PRODUCT_VIEW, limit=LIMIT, offset=OFFSET, **BOARD)
def get_bom(user, limit, offset, product="", pcb="", revision=""):
    """The BOM lines of a product or of one PCB revision, with references.

    "other_parts" are in the product but not on a PCB, such as a heatsink or an enclosure."""
    title, boards, others = find_boards(product, pcb, revision)
    lines = [(board, line) for board, _ in boards for line in board.lines.all()]
    text_of = described([line for _, line in lines])

    def show(rows):
        return [
            {
                "pcb": board.pcb.name,
                "kpn": line.kpn or None,
                "description": text_of(line),
                "quantity_on_pcb": line.amount,
                "references": line.designators,
            }
            for board, line in rows
        ]

    return {
        "bom_of": title,
        "pcbs": [board_facts(board, number) for board, number in boards],
        "other_parts": [part_line(use) for use in others],
        **page(lines, limit, offset, show),
    }


@tool(
    "Parts used in products",
    Privilege.PART_VIEW,
    Privilege.PRODUCT_VIEW,
    categories=texts("Codes or names of categories, for example connectors. Empty means all."),
    query=text("Words that the KPN or description must contain."),
    products=texts("Names of products. Empty means all that are not discontinued."),
    include_discontinued=yes_no("Also count discontinued products.", default=False),
    units=UNITS,
    limit=LIMIT,
    offset=OFFSET,
)
def parts_in_products(
    user, units, limit, offset, include_discontinued, categories=(), query="", products=()
):
    """List every part used in the products: quantity in each product, approved MPNs,
    datasheets and, if allowed, the best current price.

    Use this for questions such as "all connectors in our products". The quantities are
    already added up over all PCBs of a product and its parts that are not on a PCB. A price
    is for building the given number of every listed product. "could_be_missing"
    names what the list cannot know about; always tell the user about it, and about
    discontinued products that were left out. "counted_from_drafts" names PCBs that were never
    released: their parts are in the quantities, but can still change."""
    chosen = find_products(products)
    left_out = []
    if not products and not include_discontinued:
        left_out = [product.name for product in chosen if product.is_discontinued]
        chosen = [product for product in chosen if not product.is_discontinued]
    may_see_prices = Privilege.COST_VIEW in user.privileges
    found = used_parts(chosen, categories=find_categories(categories), query=query)
    no_rate = []

    def show(rows):
        rows = list(rows)
        add_details(rows)
        if may_see_prices:
            currency, missing = add_prices(rows, units)
            no_rate.extend(missing)
        values = defaultdict(dict)
        waiting = waiting_mpns([row.pk for row in rows])
        shown = ParameterValue.objects.filter(revision__in=[row.part.shown_id for row in rows])
        for value in shown.select_related("parameter"):
            values[value.revision_id][value.parameter.name] = value.shown
        answer = []
        for row in rows:
            entry = {
                "kpn": row.part.kpn,
                "description": row.part.shown_description,
                "category": str(row.part.category),
                **use_facts(row.part),
                "values": values[row.part.shown_id],
                "quantity_in_one": {str(product): amount for product, amount in row.in_products},
                "mpns": [mpn_facts(item) for item in row.items],
                "mpns_waiting_for_approval": [str(item) for item in waiting[row.part.pk]],
                "page": link("part_detail", row.part.kpn),
            }
            if may_see_prices:
                entry["price"] = price_facts(row.price, currency)
            answer.append(entry)
        return answer

    unknown = [
        {"kpn": kpn or None, "description": text, "products": [str(p) for p in products]}
        for kpn, text, products in found.unknown
    ]
    return {
        "products_checked": [product.name for product in found.products],
        "discontinued_left_out": left_out,
        "counted_from_drafts": [f"{revision} in {product}" for product, revision in found.drafts],
        "prices": f"for {units} of every product" if may_see_prices else "not allowed",
        **page(found.rows, limit, offset, show),
        "could_be_missing": {
            "bom_lines_without_known_part": unknown[:MOST_ROWS],
            "bom_lines_without_known_part_total": len(unknown),
            "products_without_bom": [product.name for product in found.no_bom],
            "currencies_without_exchange_rate": no_rate,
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
    if not lines and not direct and not Part.objects.filter(kpn=kpn).exists():
        raise NotPossible(f"There is no part {kpn}, and no BOM contains it.")
    products = {product for product, _ in direct}
    products |= {product for line in lines for product, _ in line.products}
    return {
        "kpn": kpn,
        "directly_in_products": {product.name: amount for product, amount in direct},
        "discontinued": sorted(product.name for product in products if product.is_discontinued),
        **page(lines, limit, offset, show),
    }


def last_paid(revisions, *, only):
    """The newest purchase of each PCB, of any revision unless only these are wanted."""
    wanted = {"revision__in": revisions}
    if not only:
        wanted = {"revision__pcb__in": [revision.pcb_id for revision in revisions]}
    newest = {}
    for purchase in Purchase.objects.filter(removed_at=None, **wanted).select_related(
        "revision__pcb"
    ):
        newest.setdefault(purchase.revision.pcb_id, purchase)
    return [
        {
            "pcb": purchase.revision.pcb.name,
            "revision": purchase.revision.name,
            "price_for_one_board": plain(purchase.price),
            "currency": purchase.currency,
            "boards_bought": purchase.quantity,
            "ems": purchase.supplier,
            "ordered": purchase.ordered_on.isoformat(),
        }
        for purchase in newest.values()
    ]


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
    are missing in the total. "last_paid" is what the EMS was really paid for an assembled
    board; it is empty if no purchase was entered."""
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
        "last_paid": last_paid([board for board, _ in boards], only=bool(revision)),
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


def what_changes(subject):
    """What the review decides about, shortly."""
    if isinstance(subject, ApprovedSource):
        return {
            "changes": f"{subject.part} may then use {subject.manufacturer_part}.",
            "restriction": subject.restriction,
        }
    if isinstance(subject, ManufacturerPart):
        return {"changes": "The MPN may then be used.", "mpn": mpn_facts(subject)}
    if isinstance(subject, PcbRevision):
        found = compare_pcb(subject)
        problems = {"bom_problems": dict(count_problems(with_approved_mpns(subject.lines.all())))}
        if found is None:
            first = "The first release of this PCB. Call get_bom for its parts."
            return {"changes": first, **problems}
        counts = {title.lower(): len(rows) for title, _, rows in found.bom.sections}
        return {
            "changes": f"Compared with revision {found.name}. Call compare_pcb_revisions.",
            "bom_lines": counts,
            **problems,
        }
    found = compare_part(subject)
    if found is None:
        changes = "A new part. Call get_part for its values."
    else:
        rows = [row for group in found.groups for row in group.changed]
        changes = [{"what": r.name, "before": r.before, "after": r.after} for r in rows]
    return {
        "changes": changes,
        "reason": subject.change_reason,
        "new_mpns": [
            {
                "mpn": str(use.manufacturer_part),
                "description": use.manufacturer_part.description,
                "mpn_approval": use.manufacturer_part.get_state_display(),
                "restriction": use.restriction,
            }
            for use in mpns_of(subject)
        ],
        "mpns_already_in_use": [
            str(use.manufacturer_part)
            for use in subject.part.sources.filter(
                state=ApprovedSource.State.APPROVED
            ).select_related("manufacturer_part__manufacturer")
        ],
    }


@tool("My reviews", either=(Privilege.PART_VIEW, Privilege.PRODUCT_VIEW))
def my_reviews(user):
    """What waits for the user's review and what it would change, and their own open work.
    At most 50 of each kind.

    Reviews can only be answered on their page in PartStudio, never through this connection."""
    # What waits depends on the user's right to approve, which no connection ever has. It is
    # only read here to choose the rows, and only from the areas this connection may see.
    person = User.objects.get(pk=user.pk)
    hidden = {Privilege.PART_VIEW.value, Privilege.PRODUCT_VIEW.value} - user.privileges
    person.privileges = person.privileges - hidden

    def show(items, more=lambda item: {}):
        return [
            {
                "what": str(item),
                "state": item.get_state_display(),
                "review": settings.BASE_URL + place(item),
                "page": settings.BASE_URL + home(item),
                **more(item),
            }
            for item in items
            if reviews.kind_of(item).view in person.privileges
        ]

    return {
        "waiting_for_me": show(reviews.waiting_for(person), what_changes),
        "asked_someone_else": show(reviews.waiting_for_others(person)),
        "my_open_work": show(reviews.own_work(person)),
    }
