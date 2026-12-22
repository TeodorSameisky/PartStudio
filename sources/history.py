"""The history of a KPN or an MPN, read from the audit events."""

from django.db.models import Q

from audit.history import about
from audit.models import AuditEvent
from sources.models import ApprovedSource


def part_history(part):
    """The part, its revisions and MPNs, and status checks while an MPN was listed."""
    links = list(part.sources.select_related("manufacturer_part"))
    wanted = about([part]) | about(list(part.revisions.all())) | about(links)
    for link in links:
        while_listed = Q(at__gte=link.proposed_at)
        if link.state not in ApprovedSource.OPEN:
            while_listed &= Q(at__lte=link.decided_at)
        wanted |= about([link.manufacturer_part]) & Q(action="mpn.status") & while_listed
    return AuditEvent.objects.filter(wanted).order_by("-at")


def mpn_history(item):
    """The MPN, its use for parts, and changes to its manufacturer since it exists."""
    maker = about([item.manufacturer]) & Q(
        action__in=["manufacturer.changed", "manufacturer.merged"], at__gte=item.created_at
    )
    wanted = about([item]) | about(list(item.uses.all())) | maker
    return AuditEvent.objects.filter(wanted).order_by("-at")
