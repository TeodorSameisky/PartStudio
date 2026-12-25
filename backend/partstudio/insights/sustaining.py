"""What needs attention so that the parts of current products stay available."""

from dataclasses import dataclass
from uuid import UUID

from django.db.models import Count, Q

from partstudio.domain.manufacturers.models import ENDING, ManufacturerPart, MpnStatus
from partstudio.domain.manufacturers.mpns import check_due
from partstudio.domain.parts.models import MpnUse
from partstudio.domain.products.models import Product
from partstudio.insights.used_parts import UsedPart, UsedParts, used_parts
from partstudio.platform.reviews.models import State


@dataclass(frozen=True)
class PartAtRisk:
    """A part with an approved MPN that is being discontinued."""

    id: UUID
    active: int  # approved MPNs that are still made
    ending: int


def parts_at_risk() -> list[PartAtRisk]:
    """The parts with the fewest active MPNs come first."""
    status = "manufacturer_part__status"
    rows = (
        MpnUse.objects.filter(state=State.APPROVED)
        .order_by()
        .values("part")
        .annotate(
            active=Count("pk", filter=Q(**{status: MpnStatus.ACTIVE})),
            ending=Count("pk", filter=Q(**{f"{status}__in": ENDING})),
        )
        .filter(ending__gt=0)
        .order_by("active", "part__kpn_order", "part__kpn")
        .values_list("part", "active", "ending")
    )
    return [PartAtRisk(*row) for row in rows]


def parts_without_mpn(found: UsedParts) -> list[UsedPart]:
    """Parts that cannot be bought, because no MPN is approved, but are still needed."""
    return [part for part in found.parts if not part.has_mpn and part.needed_by]


def all_used_parts() -> UsedParts:
    return used_parts(Product.objects.all())


def count_checks_due() -> int:
    """MPNs whose status nobody checked for a year."""
    return check_due(ManufacturerPart.objects.all()).count()
