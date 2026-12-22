"""One search for parts, MPNs, products and PCBs."""

from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Q
from django.urls import reverse

from accounts.privileges import Privilege
from parts.search import find_parts
from products.models import Pcb, Product
from products.search import name_has
from sources.models import match_key
from sources.search import find_mpns


@dataclass
class Found:
    name: str
    about: str
    url: str
    exact: bool  # what was typed is its whole name


@dataclass
class Group:
    title: str
    total: int
    items: list
    url: str  # the list page with the same search


def find(user, text, *, most):
    """The groups with a result that the user may see, each with at most this many items."""
    text = text.strip()
    if not text:
        return []
    groups = []
    if Privilege.PART_VIEW in user.privileges:
        groups += [_parts(text, most), _mpns(text, most)]
    if Privilege.PRODUCT_VIEW in user.privileges:
        groups += [_products(text, most), _pcbs(text, most)]
    return [group for group in groups if group.total]


def only_match(groups):
    """The address of what the user must have meant, if there is no doubt."""
    items = [item for group in groups for item in group.items]
    exact = [item for item in items if item.exact]
    if len(exact) == 1:
        return exact[0].url
    return items[0].url if sum(group.total for group in groups) == 1 else None


def _group(title, page, text, rows, most, show, exact):
    """Exact matches come first, so the limit never hides them."""
    first = list(rows.filter(exact)[:most])
    rest = rows.exclude(pk__in=[row.pk for row in first])[: most - len(first)]
    items = [Found(*show(row), exact=row in first) for row in [*first, *rest]]
    return Group(title, rows.count(), items, f"{reverse(page)}?{urlencode({'q': text})}")


def _parts(text, most):
    def show(part):
        about = " · ".join(filter(None, [part.warning, part.shown_description]))
        return part.kpn, about, reverse("part_detail", args=[part.kpn])

    return _group(
        "Parts", "part_list", text, find_parts(query=text), most, show, Q(kpn__iexact=text)
    )


def _mpns(text, most):
    def show(item):
        about = " · ".join(filter(None, [item.manufacturer.name, item.description]))
        return item.mpn, about, reverse("mpn_detail", args=[item.pk])

    key = match_key(text)
    exact = Q(key=key) if key else Q(pk__in=[])
    return _group("MPNs", "mpn_list", text, find_mpns(query=text), most, show, exact)


def _products(text, most):
    def show(product):
        return product.name, product.description, reverse("product_detail", args=[product.pk])

    rows = Product.objects.filter(name_has(text))
    return _group("Products", "product_list", text, rows, most, show, Q(name__iexact=text))


def _pcbs(text, most):
    def show(pcb):
        return pcb.name, pcb.description, reverse("pcb_detail", args=[pcb.pk])

    rows = Pcb.objects.filter(Q(name__icontains=text) | Q(description__icontains=text))
    return _group("PCBs", "pcb_list", text, rows, most, show, Q(name__iexact=text))
