"""Rules for products and what they contain."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction

from partstudio.core.errors import Conflict, Invalid, need_reason
from partstudio.core.models import lock
from partstudio.core.text import one_line, plain
from partstudio.domain.parts.models import Part
from partstudio.domain.products.models import (
    Lifecycle,
    Pcb,
    Product,
    ProductPart,
    ProductPcb,
    Tag,
)
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


@dataclass(frozen=True)
class ProductDetails:
    """What people enter about a product."""

    name: str
    lifecycle: str = Lifecycle.DEVELOPMENT
    tags: tuple[str, ...] = ()
    description: str = ""


def _find_tags(names: Iterable[str]) -> list[Tag]:
    """Tags by name, whatever their case. New ones are created."""
    found = {}
    for name in filter(None, map(one_line, names)):
        if len(name) > 80:
            raise Invalid(fields={"tags": "A tag can have at most 80 characters."})
        tag, _ = Tag.objects.get_or_create(name__iexact=name, defaults={"name": name})
        found[tag.pk] = tag
    return list(found.values())


def _state(product: Product) -> dict[str, Any]:
    return {
        "name": product.name,
        "lifecycle": product.get_lifecycle_display(),
        "tags": sorted(product.tags.values_list("name", flat=True)),
        "description": product.description,
    }


def _save(product: Product, details: ProductDetails) -> None:
    product.name, product.lifecycle = details.name.strip(), details.lifecycle
    product.description = details.description.strip()
    product.save_checked()
    product.tags.set(_find_tags(details.tags))
    Tag.objects.filter(products=None).delete()


@transaction.atomic
def create_product(actor: User, details: ProductDetails) -> Product:
    require(actor, Privilege.PRODUCT_EDIT)
    product = Product()
    _save(product, details)
    record(actor, "product.created", product, after=_state(product))
    return product


@transaction.atomic
def update_product(
    actor: User, product: Product, version: int, details: ProductDetails, *, reason: str
) -> Product:
    require(actor, Privilege.PRODUCT_EDIT)
    reason = need_reason(reason)
    product = lock(product, version)
    before = _state(product)
    product.version += 1
    _save(product, details)
    record_change(actor, "product.changed", product, before, _state(product), reason=reason)
    return product


# --- What a product contains -----------------------------------------------


type Use = ProductPcb | ProductPart


def _kind(use: Use) -> str:
    return "pcb" if isinstance(use, ProductPcb) else "part"


def _use_state(use: Use) -> dict[str, Any]:
    name = use.pcb.name if isinstance(use, ProductPcb) else use.part.kpn
    return {_kind(use): name, "quantity": plain(Decimal(use.quantity))}


@transaction.atomic
def add_pcb(
    actor: User, product: Product, pcb: Pcb, *, quantity: int = 1, reason: str = ""
) -> ProductPcb:
    require(actor, Privilege.PRODUCT_EDIT)
    product, pcb = lock(product), lock(pcb)  # the last draft of the PCB may be discarded now
    if product.pcbs.filter(pcb=pcb).exists():
        raise Conflict(f"{product} already uses {pcb}. Change its quantity there.")
    if pcb.current_id is None:
        raise Conflict(f"{pcb} has no revision yet.")
    use = ProductPcb(product=product, pcb=pcb, quantity=quantity).save_checked()
    record(actor, "product.pcb_added", product, after=_use_state(use), reason=reason.strip())
    return use


@transaction.atomic
def add_part(
    actor: User, product: Product, kpn: str, *, quantity: Decimal = Decimal(1), reason: str = ""
) -> ProductPart:
    """Put a part into the product itself, such as a heatsink or an enclosure."""
    require(actor, Privilege.PRODUCT_EDIT)
    product, kpn = lock(product), kpn.strip()
    part = Part.objects.select_related("replaced_by").filter(kpn=kpn).first()
    if part is None:
        raise Invalid(fields={"kpn": f"There is no part {kpn}. Create it first."})
    if part.do_not_use:
        raise Conflict(f"{part}: {part.warning}.")
    if product.parts.filter(part=part).exists():
        raise Conflict(f"{product} already contains {part}. Change its quantity there.")
    use = ProductPart(product=product, part=part, quantity=quantity).save_checked()
    record(actor, "product.part_added", product, after=_use_state(use), reason=reason.strip())
    return use


@transaction.atomic
def change_quantity[U: (ProductPcb, ProductPart)](
    actor: User, use: U, quantity: Decimal, *, reason: str
) -> U:
    """Use another number of the same PCB or part."""
    require(actor, Privilege.PRODUCT_EDIT)
    reason = need_reason(reason)
    if isinstance(use, ProductPcb) and quantity != quantity.to_integral_value():
        raise Invalid(fields={"quantity": "Enter a whole number."})
    product, use = lock(use.product), lock(use)
    before = _use_state(use)
    use.quantity = quantity  # type: ignore[assignment]  # checked by the model
    use.save_checked()
    use.refresh_from_db()
    after = _use_state(use)
    if before != after:
        # The PCB or part is the same on both sides, but the entry has to say which one it is.
        action = f"product.{_kind(use)}_changed"
        record(actor, action, product, before=before, after=after, reason=reason)
    return use


@transaction.atomic
def remove_use(actor: User, use: Use, *, reason: str) -> None:
    require(actor, Privilege.PRODUCT_EDIT)
    reason = need_reason(reason)
    product, use = lock(use.product), lock(use)
    action = f"product.{_kind(use)}_removed"
    record(actor, action, product, before=_use_state(use), reason=reason)
    use.delete()
