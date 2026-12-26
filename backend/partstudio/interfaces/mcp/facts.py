"""Pieces of answers that several tools share, and finding things by the names people use."""

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.conf import settings

from partstudio.core.errors import Conflict, Invalid, Missing
from partstudio.core.text import match_key, plain
from partstudio.domain.manufacturers.makers import find_manufacturer
from partstudio.domain.manufacturers.models import ManufacturerPart, MpnStatus, Rohs
from partstudio.domain.parts.models import Category, Organisation, Part
from partstudio.domain.parts.parameters import field_of
from partstudio.domain.pricing.cost import Choice
from partstudio.domain.pricing.distributors import ProviderAnswer, kept_prices
from partstudio.domain.pricing.offers import OfferFor, Target, offers_by
from partstudio.domain.products.models import Pcb, PcbRevision, Product, ProductPart
from partstudio.domain.products.pcbs import KEPT
from partstudio.domain.products.usage import InProduct
from partstudio.interfaces import links
from partstudio.interfaces.mcp.registry import Facts
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import Reviewable, State
from partstudio.platform.reviews.workflow import followers, workflow_of

NO_PRICES = "This connection may not see prices."


def address(path: str) -> str:
    return f"{settings.BASE_URL}{path}"


def day(value: date | None) -> str | None:
    if isinstance(value, datetime):
        value = value.date()
    return value.isoformat() if value else None


# --- Drafts ----------------------------------------------------------------


def edit_version(subject: Reviewable) -> str:
    """Stands for the state that somebody has read. Nobody can guess it."""
    return f"{subject.pk.hex[:8]}-{subject.version}"


def check_version(expected: str, given: str) -> None:
    """Nobody can change what they have not read."""
    if given.strip() != expected:
        raise Conflict(
            "This is not the current edit_version. Read the item again and check what is different."
        )


def prepared(what: str, subject: Reviewable, **facts: Any) -> Facts:
    """The answer of every tool that writes. Nobody must take it for something approved."""
    decided_with = workflow_of(subject).belongs_to(subject) or subject
    if decided_with.state != State.DRAFT:
        waits = "In review: it waits for the approval of another person."
    elif problems := _not_ready(decided_with):
        waits = f"Draft: the user cannot send it for approval yet. {problems}"
    else:
        waits = "Draft: the user has to check it on this page and send it for approval."
    page = links.review(decided_with.AUDIT_TYPE, decided_with.pk)
    return {"done": what, "state": waits, "check_and_send": address(page), **facts}


def _not_ready(subject: Reviewable) -> str:
    """What has to be corrected first, in it and in everything that is sent with it."""
    problems = []
    for one in [subject, *followers(subject)]:
        try:
            workflow_of(one).check_ready(one)
        except Invalid as error:
            problems += error.rows or [error.message]
    return " ".join(problems)


# --- Parts and MPNs --------------------------------------------------------


def mpn_facts(item: ManufacturerPart) -> Facts:
    return {
        "manufacturer": item.manufacturer.name,
        "mpn": item.mpn,
        "status": MpnStatus(item.status).label,
        "rohs": Rohs(item.rohs).label,
        "custom_made": item.custom_made,
        "datasheet": item.datasheet_url or None,
        "page": address(links.mpn(item.pk)),
    }


def warning_facts(part: Part) -> Facts:
    return {
        "do_not_use": part.do_not_use,
        "replaced_by": part.replaced_by.kpn if part.replaced_by else None,
    }


def part_line(use: ProductPart) -> Facts:
    return {
        "kpn": use.part.kpn,
        "description": use.part.shown.description,
        "quantity": plain(use.quantity),
    }


# --- Prices ----------------------------------------------------------------


def _offers(rows: Iterable[OfferFor]) -> list[Facts]:
    return [
        {
            "supplier": row.offer.supplier,
            "source": row.offer.get_kind_display(),
            "date": day(row.offer.offered_on),
            "expired": row.offer.expired,
            "replaced_by_newer": row.replaced,
            "currency": row.offer.currency,
            "price_from_quantity": {str(one.quantity): plain(one.price) for one in row.prices},
        }
        for row in rows
    ]


def distributor_prices(answers: Iterable[ProviderAnswer]) -> list[Facts]:
    return [
        {
            "distributor": answer.provider.name,
            "seller": found.seller or None,
            "order_number": found.sku,
            "stock": found.stock,
            "currency": found.currency,
            "price_from_quantity": {str(quantity): price for quantity, price in found.breaks},
            "fetched": answer.fetched_at.isoformat(timespec="minutes"),
        }
        for answer in answers
        if answer.fetched_at
        for found in answer.offers
    ]


def offers_of(user: User, targets: Sequence[Target]) -> Callable[[Target], list[Facts] | str]:
    """A function that gives the offers for each of these MPNs or parts."""
    if not user.may(Privilege.COST_VIEW):
        return lambda target: NO_PRICES
    found = offers_by(user, targets)
    return lambda target: _offers(found.get(target.pk, []))


def prices_of(user: User, items: Sequence[ManufacturerPart]) -> Callable[[ManufacturerPart], Facts]:
    """The same with the distributor prices that were fetched recently."""
    offers = offers_of(user, items)
    if not user.may(Privilege.COST_VIEW):
        return lambda item: {"offers": offers(item)}
    kept = kept_prices(user, items)
    return lambda item: {
        "offers": offers(item),
        "distributor_prices": distributor_prices(kept.get(item.pk, [])),
    }


def price_facts(choice: Choice | None, currency: str) -> Facts | None:
    if choice is None:
        return None
    option = choice.option
    offer = option.offer
    return {
        "price_for_one": f"{choice.price:.6f}".rstrip("0").rstrip("."),
        "currency": currency,
        "at_quantity": plain(choice.amount),
        "supplier": option.supplier,
        "source": option.source.label,
        "offer_date": day(offer.offered_on) if offer else None,
        "valid_until": day(offer.valid_until) if offer else None,
        "expired": option.expired,
    }


# --- Products and PCBs -----------------------------------------------------


def pieces(rows: Iterable[InProduct]) -> dict[str, str]:
    """How many go into one of each product."""
    return {row.product.name: plain(row.quantity) for row in rows}


def board_facts(revision: PcbRevision, number: int = 1) -> Facts:
    return {
        "pcb": revision.pcb.name,
        "revision": revision.name,
        "state": State(revision.state).label,
        "pieces": number,
        "page": address(links.pcb_revision(revision.pk)),
    }


def descriptions(lines: Iterable[tuple[str, str]]) -> Callable[[str, str], str]:
    """The text for a part number and what its BOM file says, which is often nothing."""
    empty = {kpn for kpn, text in lines if kpn and not text}
    own = dict(Part.objects.filter(kpn__in=empty).values_list("kpn", "shown__description"))
    return lambda kpn, text: text or own.get(kpn, "")


# --- Finding by name -------------------------------------------------------


def find_categories(names: Iterable[str]) -> list[Category]:
    """Categories by their code or by a part of their name."""
    every, found = list(Category.objects.all()), dict[UUID, Category]()
    for name in names:
        wanted = name.strip().casefold()
        exact = [one for one in every if wanted in (one.code, one.name.casefold())]
        match = exact or [one for one in every if wanted and wanted in one.name.casefold()]
        if not match:
            raise Missing(f"There is no category “{name}”. Call list_categories.")
        found |= {category.pk: category for category in match}
    return list(found.values())


def find_category(name: str) -> Category:
    """The one category that is meant."""
    found = find_categories([name])
    if len(found) > 1:
        raise Invalid(f"Choose one of: {', '.join(map(str, found))}.")
    return found[0]


def by_parameter(category: Category, values: Mapping[str, str]) -> dict[UUID, str]:
    """Values by the ID of the parameter instead of its name."""
    known = {one.name.casefold(): one for one in category.parameters.all() if one.active}
    found = {}
    for name, value in values.items():
        parameter = known.get(name.strip().casefold())
        if parameter is None:
            names = ", ".join(one.name for one in known.values()) or "none"
            raise Invalid(f"There is no parameter “{name}”. Possible: {names}.")
        found[parameter.pk] = value
    return found


@contextmanager
def named(**names: str) -> Iterator[None]:
    """Errors inside use the names of the tool's own arguments. An AI model knows no others."""
    try:
        yield
    except Invalid as error:
        fields = {names.get(key, key): texts for key, texts in error.fields.items()}
        raise Invalid(error.message, fields=fields, rows=error.rows) from error


def parameters_by_name(category: Category | None) -> AbstractContextManager[None]:
    """The same for the values of a part, which errors call by the ID of their parameter."""
    parameters = category.parameters.all() if category else ()
    return named(**{field_of(one.pk): one.name for one in parameters})


def find_part(kpn: str) -> Part:
    parts = Part.objects.select_related("category", "organisation", "shown", "replaced_by")
    part = parts.filter(kpn__iexact=kpn.strip()).first()
    if part is None:
        raise Missing(f"There is no part {kpn}.")
    return part


def find_mpn(manufacturer: str, mpn: str) -> ManufacturerPart:
    """However manufacturer and MPN are written, unless two have almost the same MPN."""
    items = ManufacturerPart.objects.select_related("manufacturer").exclude(state=State.DISCARDED)
    maker = find_manufacturer(manufacturer)
    similar = list(items.filter(key=match_key(mpn), manufacturer=maker)) if maker else []
    found = [one for one in similar if one.mpn == mpn.strip()] or similar
    if not found:
        raise Missing(f"There is no MPN {mpn} of {manufacturer}. Call search_mpns.")
    if len(found) > 1:
        raise Invalid(f"Write the MPN exactly: {', '.join(one.mpn for one in found)}.")
    return found[0]


def find_organisation(name: str) -> Organisation:
    every = list(Organisation.objects.all())
    for organisation in every:
        if organisation.name.casefold() == name.strip().casefold():
            return organisation
    raise Missing(f"There is no organisation “{name}”. Possible: {', '.join(map(str, every))}.")


def find_products(names: Iterable[str]) -> list[Product]:
    """The products with these names, or all of them."""
    found = []
    for name in names:
        product = Product.objects.filter(name__iexact=name.strip()).first()
        if product is None:
            raise Missing(f"There is no product “{name}”. Call list_products.")
        found.append(product)
    return list(dict.fromkeys(found)) if names else list(Product.objects.all())


def find_pcb(name: str) -> Pcb:
    pcb = Pcb.objects.filter(name__iexact=name.strip()).first()
    if pcb is None:
        raise Missing(f"There is no PCB “{name}”. Call list_pcbs.")
    return pcb


def find_revision(pcb: Pcb, name: str = "") -> PcbRevision:
    """The revision with this name, or the one that is built now."""
    revisions = pcb.revisions.filter(state__in=KEPT).select_related("pcb")
    if name.strip():
        chosen = revisions.filter(name__iexact=name.strip()).first()
    else:
        chosen = pcb.current
    if chosen is None:
        names = ", ".join(revisions.values_list("name", flat=True)) or "none"
        raise Missing(f"This revision does not exist. {pcb} has: {names}.")
    return chosen


def one_of(product: str, pcb: str) -> None:
    if bool(product.strip()) == bool(pcb.strip()):
        raise Invalid("Give either product or pcb.")
