"""The history of a KPN or an MPN, read from the audit events."""

from django.db.models import Q

from audit.models import AuditEvent
from sources.models import ApprovedSource

LATEST = 10  # shown on the page itself


def _about(objects):
    """Events about these objects of one kind."""
    if not objects:
        return Q(pk__in=[])
    kind = objects[0]._meta.label_lower
    return Q(entity_type=kind, entity_id__in=[str(item.pk) for item in objects])


def part_history(part):
    """The part, its revisions and MPNs, and status checks while an MPN was listed."""
    links = list(part.sources.select_related("manufacturer_part"))
    wanted = _about([part]) | _about(list(part.revisions.all())) | _about(links)
    for link in links:
        while_listed = Q(at__gte=link.proposed_at)
        if link.state not in ApprovedSource.OPEN:
            while_listed &= Q(at__lte=link.decided_at)
        wanted |= _about([link.manufacturer_part]) & Q(action="mpn.status") & while_listed
    return AuditEvent.objects.filter(wanted).order_by("-at")


def mpn_history(item):
    """The MPN, its use for parts, and changes to its manufacturer since it exists."""
    maker = _about([item.manufacturer]) & Q(action="manufacturer.changed", at__gte=item.created_at)
    wanted = _about([item]) | _about(list(item.uses.all())) | maker
    return AuditEvent.objects.filter(wanted).order_by("-at")
