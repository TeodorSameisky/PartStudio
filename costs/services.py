"""Store the prices people received. Every price belongs to an offer or a price list."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.privileges import Privilege
from accounts.services import require
from audit.models import record
from costs.models import ExchangeRate, Purchase, Quote, QuotePrice
from costs.price_file import NotAPrice, read_breaks, read_price_list
from files.services import store
from parts.models import Part
from products.bom_file import BomProblems
from sources.models import ManufacturerName, ManufacturerPart, match_key

LARGEST_LIST = 10 * 1024 * 1024
KEPT_SKIPPED = 500


def _new_quote(actor, fields):
    quote = Quote(created_by=actor, **fields)
    quote.supplier = quote.supplier.strip()
    quote.supplier_key = match_key(quote.supplier)
    if not quote.supplier_key:
        raise ValidationError({"supplier": "Enter who made the offer."})
    if quote.valid_until and quote.valid_until < quote.quoted_on:
        raise ValidationError({"valid_until": "This is before the date of the offer."})
    quote.full_clean()
    quote.save()
    return quote


def _state(quote):
    """For the audit log. Prices are left out, because not everyone there may see them."""
    return {
        "supplier": quote.supplier,
        "offer_number": quote.reference,
        "date": str(quote.quoted_on),
        "valid_until": str(quote.valid_until or ""),
    }


@transaction.atomic
def add_offer(actor, target, *, prices, per=1, **fields):
    """Store an offer for one MPN or one KPN."""
    require(actor, Privilege.COST_EDIT)
    try:
        breaks = read_breaks(prices, fields.get("currency", "EUR"), per)
    except NotAPrice as error:
        raise ValidationError({"prices": str(error)}) from error
    quote = _new_quote(actor, fields)
    name = "part" if isinstance(target, Part) else "manufacturer_part"
    QuotePrice.objects.bulk_create(
        QuotePrice(quote=quote, quantity=quantity, price=price, **{name: target})
        for quantity, price in breaks.items()
    )
    record(actor, "quote.added", quote, after={"for": str(target), **_state(quote)})
    return quote


def import_price_list(actor, *, upload, comma=False, per=1, **fields):
    """Store a price list. Rows go to the MPN if they name one, otherwise to the KPN."""
    require(actor, Privilege.COST_EDIT)
    if upload.size > LARGEST_LIST:
        raise ValidationError({"upload": "A price list can have at most 10 MB."})
    upload.seek(0)
    try:
        rows, without = read_price_list(
            upload.read(), fields.get("currency", "EUR"), comma=comma, per=per
        )
    except BomProblems as error:
        raise ValidationError({"upload": error.problems}) from error
    prices, skipped = _match(rows)
    if not prices:
        raise ValidationError({"upload": ["No row belongs to a known part.", *skipped[:20]]})
    if without:
        skipped.append(f"{without} row{'s' * (without != 1)} without a price.")
    stored = store(upload)
    with transaction.atomic():
        fields |= {"file": stored, "file_name": upload.name[-200:]}
        quote = _new_quote(actor, {**fields, "skipped": skipped[:KEPT_SKIPPED]})
        QuotePrice.objects.bulk_create(
            QuotePrice(quote=quote, quantity=quantity, price=price, **{name: target})
            for (name, target, quantity), price in prices.items()
        )
        after = {**_state(quote), "file": quote.file_name, "prices": len(prices)}
        record(actor, "quote.imported", quote, after=after)
    return quote


def _match(rows):
    """Prices by target, and readable lines about rows without a clear target."""
    parts = Part.objects.in_bulk({row.kpn for row in rows if not row.mpn}, field_name="kpn")
    items = {}
    keys = {match_key(row.mpn) for row in rows if row.mpn}
    for item in ManufacturerPart.objects.filter(key__in=keys).select_related("manufacturer"):
        items.setdefault(item.key, []).append(item)
    makers = dict(ManufacturerName.objects.values_list("key", "manufacturer"))
    prices, skipped = {}, []
    for row in rows:
        if row.mpn:
            found = items.get(match_key(row.mpn), [])
            if row.manufacturer:
                maker = makers.get(match_key(row.manufacturer))
                found = [item for item in found if item.manufacturer_id == maker]
            exact = [item for item in found if item.mpn == row.mpn]
            found = exact or found
            name = f"MPN {row.manufacturer} {row.mpn}".replace("  ", " ")
            if len(found) > 1:
                skipped.append(f"Row {row.line}: {name} exists more than once.")
                continue
            target = ("manufacturer_part", found[0]) if found else None
        else:
            name = f"KPN {row.kpn}"
            target = ("part", parts[row.kpn]) if row.kpn in parts else None
        if target is None:
            skipped.append(f"Row {row.line}: {name} is not in PartStudio.")
            continue
        key = (*target, row.quantity)
        if prices.setdefault(key, row.price) != row.price:
            text = f"Row {row.line}: {name} has two prices for {row.quantity} pieces."
            raise ValidationError({"upload": text})
    return prices, skipped


@transaction.atomic
def remove_quote(actor, quote, *, reason):
    """Entered by mistake. It stays in the database but no longer counts."""
    require(actor, Privilege.COST_EDIT)
    if not reason.strip():
        raise ValidationError("Say why you remove it.")
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.removed_at is None:
        quote.removed_at = timezone.now()
        quote.save(update_fields=["removed_at"])
        record(actor, "quote.removed", quote, before=_state(quote), reason=reason)


@transaction.atomic
def set_rate(actor, currency, rate):
    require(actor, Privilege.PRICE_MANAGE)
    known = ExchangeRate.objects.select_for_update().filter(pk=currency).first()
    before = {"rate": str(known.rate.normalize())} if known else None
    entry = known or ExchangeRate(currency=currency)
    entry.rate = rate
    entry.full_clean()
    entry.save()
    after = {"rate": str(rate.normalize())}
    if before != after:
        record(actor, "rate.changed", entry, before=before, after=after)
    return entry


def offers_for(user, target):
    """All offers for an MPN or KPN, newest first, for its page. None without the privilege."""
    if Privilege.COST_VIEW not in user.privileges:
        return None
    prices = target.quoted.filter(quote__removed_at=None).select_related("quote__created_by")
    quotes = {}
    for price in prices.order_by("-quote__quoted_on", "-quote__created_at", "quantity"):
        quotes.setdefault(price.quote, []).append(price)
    seen, rows = set(), []
    for quote, breaks in quotes.items():
        source = (quote.kind, quote.supplier_key)
        rows.append({"quote": quote, "breaks": breaks, "replaced": source in seen})
        seen.add(source)
    return rows


# --- What was really paid --------------------------------------------------


def _purchase_state(purchase):
    return {
        "ems": purchase.supplier,
        "order_number": purchase.reference,
        "date": str(purchase.ordered_on),
        "boards": purchase.quantity,
    }


@transaction.atomic
def add_purchase(actor, revision, **fields):
    require(actor, Privilege.COST_EDIT)
    if not revision.is_released:
        raise ValidationError("Release the revision first, so it is clear what was bought.")
    purchase = Purchase(revision=revision, created_by=actor, **fields)
    purchase.full_clean()
    purchase.save()
    record(actor, "purchase.added", purchase, after=_purchase_state(purchase))
    return purchase


@transaction.atomic
def remove_purchase(actor, purchase, *, reason):
    require(actor, Privilege.COST_EDIT)
    if not reason.strip():
        raise ValidationError("Say why you remove it.")
    purchase = Purchase.objects.select_for_update().get(pk=purchase.pk)
    if purchase.removed_at is None:
        purchase.removed_at = timezone.now()
        purchase.save(update_fields=["removed_at"])
        state = _purchase_state(purchase)
        record(actor, "purchase.removed", purchase, before=state, reason=reason)
