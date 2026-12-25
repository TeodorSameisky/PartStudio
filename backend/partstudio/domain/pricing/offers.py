"""Store the prices people received. Every price belongs to an offer or a price list."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import IO, Any
from uuid import UUID

from django.db import transaction
from django.db.models import Count, QuerySet
from django.utils import timezone

from partstudio.core.errors import Invalid, need_reason
from partstudio.core.models import lock
from partstudio.core.text import match_key
from partstudio.domain.manufacturers.models import ManufacturerName, ManufacturerPart
from partstudio.domain.manufacturers.names import maker_key
from partstudio.domain.parts.models import Part
from partstudio.domain.pricing.models import Offer, OfferKind, OfferPrice, Purchase
from partstudio.domain.pricing.price_file import PriceRow, read_price_list
from partstudio.domain.pricing.price_text import NotAPrice, PriceFormat, read_breaks
from partstudio.platform.audit.log import record
from partstudio.platform.files.store import limit_size, store
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State

LARGEST_LIST = 10  # MB
KEPT_SKIPPED = 500

type Target = Part | ManufacturerPart


@dataclass(frozen=True)
class OfferDetails:
    """What people enter about an offer or a price list."""

    supplier: str
    currency: str
    kind: str = OfferKind.OFFER
    reference: str = ""
    offered_on: date = field(default_factory=timezone.localdate)
    valid_until: date | None = None


def _new_offer(actor: User, details: OfferDetails) -> Offer:
    offer = Offer(
        created_by=actor,
        kind=details.kind,
        supplier=details.supplier.strip(),
        supplier_key=match_key(details.supplier),
        reference=details.reference.strip(),
        offered_on=details.offered_on,
        valid_until=details.valid_until,
        currency=details.currency,
    )
    if not offer.supplier_key:
        raise Invalid(fields={"supplier": "Enter who made the offer."})
    if offer.valid_until and offer.valid_until < offer.offered_on:
        raise Invalid(fields={"valid_until": "This is before the date of the offer."})
    return offer


def _state(offer: Offer) -> dict[str, Any]:
    """For the audit log. Prices are left out, because not everyone there may see them."""
    return {
        "supplier": offer.supplier,
        "offer_number": offer.reference,
        "date": str(offer.offered_on),
        "valid_until": str(offer.valid_until or ""),
    }


@transaction.atomic
def add_offer(
    actor: User,
    target: Target,
    details: OfferDetails,
    *,
    prices: Iterable[tuple[int, str]],
    per: int = 1,
) -> Offer:
    """Store an offer for one MPN or one KPN. Given are smallest quantities and typed prices."""
    require(actor, Privilege.COST_EDIT)
    try:
        breaks = read_breaks(prices, PriceFormat(details.currency, per=per))
    except NotAPrice as error:
        raise Invalid(fields={"prices": str(error)}) from error
    offer = _new_offer(actor, details).save_checked()
    OfferPrice.objects.bulk_create(
        OfferPrice(offer=offer, quantity=quantity, price=price, **_target(target))
        for quantity, price in breaks.items()
    )
    record(actor, "offer.added", offer, after={"for": str(target), **_state(offer)})
    return offer


def _target(target: Target) -> dict[str, Any]:
    return {"part" if isinstance(target, Part) else "manufacturer_part": target}


def import_price_list(
    actor: User,
    details: OfferDetails,
    *,
    name: str,
    upload: IO[bytes],
    decimal_comma: bool = False,
    per: int = 1,
) -> Offer:
    """Store a price list. Rows go to the MPN if they name one, otherwise to the KPN."""
    require(actor, Privilege.COST_EDIT)
    limit_size(upload, LARGEST_LIST, "A price list")
    offer = _new_offer(actor, details)
    style = PriceFormat(details.currency, decimal_comma, per)
    rows, without = read_price_list(upload.read(), style)
    prices, skipped = _match(rows)
    if not prices:
        raise Invalid("No row belongs to a known part.", rows=skipped[:20])
    if without:
        skipped.append(f"{without} row{'s' * (without != 1)} without a price.")
    offer.file, offer.file_name = store(upload), name[-200:]
    offer.skipped = skipped[:KEPT_SKIPPED]
    with transaction.atomic():
        offer.save_checked()
        OfferPrice.objects.bulk_create(
            OfferPrice(offer=offer, quantity=quantity, price=row.price, **_target(target))
            for (target, quantity), row in prices.items()
        )
        after = {**_state(offer), "file": offer.file_name, "prices": len(prices)}
        record(actor, "offer.imported", offer, after=after)
    return offer


def _match(
    rows: Sequence[PriceRow],
) -> tuple[dict[tuple[Target, int], PriceRow], list[str]]:
    """Rows by target and quantity, and readable lines about rows without a clear target."""
    parts = Part.objects.in_bulk({row.kpn for row in rows if not row.mpn}, field_name="kpn")
    keys = {match_key(row.mpn) for row in rows if row.mpn}
    items: dict[str, list[ManufacturerPart]] = {}
    known = ManufacturerPart.objects.exclude(state=State.DISCARDED).filter(key__in=keys)
    for item in known.select_related("manufacturer"):
        items.setdefault(item.key, []).append(item)
    makers = dict(ManufacturerName.objects.values_list("key", "manufacturer"))
    prices: dict[tuple[Target, int], PriceRow] = {}
    skipped = []
    for row in rows:
        if row.mpn:
            name = " ".join(filter(None, ["MPN", row.manufacturer, row.mpn]))
            found = _named(row, items.get(match_key(row.mpn), []), makers)
            if len(found) > 1:
                skipped.append(f"Row {row.line}: {name} exists more than once.")
                continue
            target: Target | None = found[0] if found else None
        else:
            name, target = f"KPN {row.kpn}", parts.get(row.kpn)
        if target is None:
            skipped.append(f"Row {row.line}: {name} is not in PartStudio.")
            continue
        if prices.setdefault((target, row.quantity), row).price != row.price:
            text = f"Row {row.line}: {name} has two prices for {row.quantity} pieces."
            raise Invalid("The price list has problems.", rows=[text])
    return prices, skipped


def _named(
    row: PriceRow, found: list[ManufacturerPart], makers: dict[str, UUID]
) -> list[ManufacturerPart]:
    """The MPNs that a row can mean. The exact spelling decides if there are several."""
    if row.manufacturer:
        maker = makers.get(maker_key(row.manufacturer))
        found = [item for item in found if item.manufacturer_id == maker]
    return [item for item in found if item.mpn == row.mpn] or found


@transaction.atomic
def remove_offer(actor: User, offer: Offer, *, reason: str) -> Offer:
    """Entered by mistake. It stays in the database but no longer counts."""
    require(actor, Privilege.COST_EDIT)
    reason = need_reason(reason, "Say why you remove it.")
    offer = lock(offer)
    if offer.removed_at is None:
        offer.removed_at = timezone.now()
        offer.save(update_fields=["removed_at"])
        record(actor, "offer.removed", offer, before=_state(offer), reason=reason)
    return offer


# --- Reading ---------------------------------------------------------------


@dataclass
class OfferFor:
    """What an offer says about one MPN or KPN."""

    offer: Offer
    prices: list[OfferPrice]
    replaced: bool  # the same supplier made a newer one


def offers_for(user: User, target: Target) -> list[OfferFor]:
    """All offers for an MPN or KPN, the newest first."""
    require(user, Privilege.COST_VIEW)
    return offers_by(user, [target]).get(target.pk, [])


def offers_by(user: User, targets: Sequence[Target]) -> dict[UUID, list[OfferFor]]:
    """The same for several MPNs, or several KPNs, by their ID."""
    require(user, Privilege.COST_VIEW)
    if not targets:
        return {}
    name = "part" if isinstance(targets[0], Part) else "manufacturer_part"
    prices = OfferPrice.objects.filter(offer__removed_at=None, **{f"{name}__in": targets})
    prices = prices.select_related("offer__created_by").order_by(
        "-offer__offered_on", "-offer__created_at", "quantity"
    )
    rows: dict[tuple[UUID, UUID], OfferFor] = {}
    seen: set[tuple[UUID, str, str]] = set()
    found: dict[UUID, list[OfferFor]] = {}
    for price in prices:
        target, offer = getattr(price, f"{name}_id"), price.offer
        row = rows.get((target, offer.pk))
        if row is None:
            source = (target, offer.kind, offer.supplier_key)
            row = OfferFor(offer, [], replaced=source in seen)
            seen.add(source)
            rows[target, offer.pk] = row
            found.setdefault(target, []).append(row)
        row.prices.append(price)
    return found


def price_lists(user: User) -> QuerySet[Offer]:
    """Imported price lists, the newest first."""
    require(user, Privilege.COST_VIEW)
    return Offer.objects.filter(removed_at=None, file__isnull=False)


def covered(offers: Iterable[Offer]) -> dict[UUID, tuple[int, int]]:
    """For how many MPNs and KPNs each of these offers has prices."""
    counted = OfferPrice.objects.filter(offer__in=[offer.pk for offer in offers]).order_by()
    rows = counted.values_list("offer").annotate(
        Count("manufacturer_part", distinct=True), Count("part", distinct=True)
    )
    return {offer: (mpns, kpns) for offer, mpns, kpns in rows}


def known_suppliers() -> list[str]:
    """Names that were used before, so nobody types a second spelling."""
    offers = Offer.objects.order_by().values_list("supplier")
    names = offers.union(Purchase.objects.order_by().values_list("supplier"))
    return sorted((name for (name,) in names), key=str.casefold)
