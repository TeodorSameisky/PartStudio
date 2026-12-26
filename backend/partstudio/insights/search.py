"""One search for parts, MPNs, symbols and footprints, products and PCBs."""

from collections.abc import Callable
from dataclasses import dataclass

from django.db.models import Model, Q, QuerySet

from partstudio.core.text import match_key
from partstudio.domain.cad.models import LibraryItem
from partstudio.domain.cad.queries import find_items
from partstudio.domain.manufacturers.models import ManufacturerPart
from partstudio.domain.manufacturers.queries import find_mpns
from partstudio.domain.parts.models import Part
from partstudio.domain.parts.queries import find_parts
from partstudio.domain.products.models import Pcb, Product
from partstudio.domain.products.queries import find_pcbs, find_products
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


@dataclass(frozen=True)
class Hit:
    key: str  # the KPN of a part, the ID of everything else
    name: str
    about: str
    exact: bool  # what was typed is its whole name


@dataclass(frozen=True)
class Hits:
    """What was found in one area."""

    area: str  # parts, mpns, library, products or pcbs
    total: int
    items: list[Hit]


def search(user: User, text: str, *, most: int) -> list[Hits]:
    """The areas with a result that the user may see, each with at most this many items."""
    text = text.strip()
    if not text:
        return []
    found = []
    if user.may(Privilege.PART_VIEW):
        exact = Q(kpn__iexact=text)
        found.append(_hits("parts", find_parts(query=text), exact, _part, most))
        key = match_key(text)
        exact = Q(key=key) if key else Q(pk__in=[])
        found.append(_hits("mpns", find_mpns(query=text), exact, _mpn, most))
        exact = Q(name__iexact=text)
        found.append(_hits("library", find_items(query=text), exact, _item, most))
    if user.may(Privilege.PRODUCT_VIEW):
        exact = Q(name__iexact=text)
        found.append(_hits("products", find_products(query=text), exact, _product, most))
        found.append(_hits("pcbs", find_pcbs(query=text), exact, _pcb, most))
    return [hits for hits in found if hits.total]


def only_match(found: list[Hits]) -> tuple[str, Hit] | None:
    """What the user must have meant, if there is no doubt."""
    every = [(hits.area, item) for hits in found for item in hits.items]
    exact = [(area, item) for area, item in every if item.exact]
    if len(exact) == 1:
        return exact[0]
    return every[0] if sum(hits.total for hits in found) == 1 else None


def _hits[T: Model](
    area: str, rows: QuerySet[T], exact: Q, show: Callable[[T], tuple[str, str, str]], most: int
) -> Hits:
    """Exact matches come first, so the limit never hides them."""
    first = list(rows.filter(exact)[:most])
    rest = rows.exclude(pk__in=[row.pk for row in first])[: most - len(first)]
    items = [Hit(*show(row), exact=row in first) for row in [*first, *rest]]
    return Hits(area, rows.count(), items)


def _part(part: Part) -> tuple[str, str, str]:
    about = " · ".join(filter(None, [part.warning, part.shown.description]))
    return part.kpn, part.kpn, about


def _mpn(item: ManufacturerPart) -> tuple[str, str, str]:
    about = " · ".join(filter(None, [item.manufacturer.name, item.description]))
    return str(item.pk), item.mpn, about


def _item(item: LibraryItem) -> tuple[str, str, str]:
    description = item.shown.facts["description"]
    about = " · ".join(filter(None, [item.get_kind_display(), description]))
    return str(item.pk), item.name, about


def _product(product: Product) -> tuple[str, str, str]:
    return str(product.pk), product.name, product.description


def _pcb(pcb: Pcb) -> tuple[str, str, str]:
    return str(pcb.pk), pcb.name, pcb.description
