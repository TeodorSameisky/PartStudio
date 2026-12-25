"""Rules for manufacturers and the spellings of their names."""

from typing import Any
from uuid import UUID

from django.db import transaction

from partstudio.core.errors import Conflict, Invalid, Missing, need_reason
from partstudio.core.models import lock
from partstudio.domain.manufacturers.models import (
    Manufacturer,
    ManufacturerName,
    ManufacturerPart,
)
from partstudio.domain.manufacturers.names import looks_alike, maker_key
from partstudio.domain.manufacturers.signals import manufacturer_changed
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


def find_manufacturer(name: str) -> Manufacturer | None:
    """The manufacturer that surely is meant, in whatever spelling."""
    names = ManufacturerName.objects.filter(key=maker_key(name)).select_related("manufacturer")
    found = names.first()
    return found.manufacturer if found else None


def similar_manufacturers(name: str, *, besides: Manufacturer | None = None) -> list[Manufacturer]:
    """Manufacturers that probably are the same company, for a person to decide."""
    names = ManufacturerName.objects.select_related("manufacturer")
    if besides:
        names = names.exclude(manufacturer=besides)
    found = {
        entry.manufacturer_id: entry.manufacturer
        for entry in names
        if looks_alike(entry.name, name)
    }
    return sorted(found.values(), key=lambda maker: maker.name.casefold())


def _state(manufacturer: Manufacturer) -> dict[str, Any]:
    names = manufacturer.names.values_list("name", flat=True)
    return {"name": manufacturer.name, "names": list(names)}


def _add_name(manufacturer: Manufacturer, name: str) -> None:
    key = maker_key(name)
    if not key:
        raise Invalid("A manufacturer's name needs letters or digits.")
    known = ManufacturerName.objects.filter(key=key).select_related("manufacturer").first()
    if known and known.manufacturer != manufacturer:
        raise Conflict(f"“{name}” already means {known.manufacturer}.")
    if not known:
        ManufacturerName(manufacturer=manufacturer, name=name, key=key).save_checked()


def create_manufacturer(actor: User, name: str) -> Manufacturer:
    """Manufacturers are created together with their first MPN, inside its transaction."""
    manufacturer = Manufacturer(name=name.strip()).save_checked()
    _add_name(manufacturer, manufacturer.name)
    record(actor, "manufacturer.created", manufacturer)
    return manufacturer


@transaction.atomic
def update_manufacturer(
    actor: User,
    manufacturer: Manufacturer,
    *,
    name: str,
    reason: str,
    add: str = "",
    remove: UUID | None = None,
) -> Manufacturer:
    """Rename it, or add or remove a spelling. Earlier names keep working."""
    require(actor, Privilege.SOURCE_DRAFT)
    reason = need_reason(reason)
    manufacturer = lock(manufacturer)
    before = _state(manufacturer)
    manufacturer.name = name.strip()
    _add_name(manufacturer, manufacturer.name)
    if add.strip():
        _add_name(manufacturer, add.strip())
    if remove:
        spelling = manufacturer.names.filter(pk=remove).first()
        if spelling is None:
            raise Missing("This spelling was removed already.")
        if spelling.key == maker_key(name):
            raise Conflict("The name of the manufacturer cannot be removed.")
        spelling.delete()
    manufacturer.save_checked()
    after = _state(manufacturer)
    if record_change(actor, "manufacturer.changed", manufacturer, before, after, reason=reason):
        manufacturer_changed.send(Manufacturer, manufacturer=manufacturer)
    return manufacturer


@transaction.atomic
def merge_manufacturers(
    actor: User, manufacturer: Manufacturer, other: Manufacturer, *, reason: str
) -> Manufacturer:
    """Move all MPNs and spellings of `other` to this manufacturer. `other` disappears."""
    require(actor, Privilege.SOURCE_APPROVE)  # approved MPNs change their manufacturer
    reason = need_reason(reason)
    if manufacturer.pk == other.pk:
        raise Invalid("Choose another manufacturer.")
    locked = Manufacturer.objects.select_for_update().order_by("pk")
    both = locked.in_bulk([manufacturer.pk, other.pk])
    if len(both) != 2:
        raise Missing("One of the manufacturers no longer exists.")
    manufacturer, other = both[manufacturer.pk], both[other.pk]
    ours = set(manufacturer.parts.values_list("key", flat=True))
    twice = sorted(mpn for mpn, key in other.parts.values_list("mpn", "key") if key in ours)
    if twice:
        raise Conflict(f"Both have the MPN {', '.join(twice[:5])}. Correct that first.")
    before = _state(manufacturer)
    moved = list(other.parts.values_list("mpn", flat=True))
    ManufacturerPart.objects.filter(manufacturer=other).update(manufacturer=manufacturer)
    other.names.update(manufacturer=manufacturer)
    name = other.name
    other.delete()
    after = {**_state(manufacturer), "merged": f"{name}: {', '.join(moved) or 'no MPNs'}"}
    record_change(actor, "manufacturer.merged", manufacturer, before, after, reason=reason)
    manufacturer_changed.send(Manufacturer, manufacturer=manufacturer)
    return manufacturer
