"""Shortcuts for tests that need an approved item but do not test the approval."""

from sources import services
from sources.models import ApprovedSource, ManufacturerPart

State = ApprovedSource.State


def ready(item):
    """The MPN itself is approved, so parts can use it."""
    ManufacturerPart.objects.filter(pk=item.pk).update(state=ManufacturerPart.State.APPROVED)
    item.refresh_from_db()
    return item


def use(actor, approver, part, item):
    """The part uses the MPN, whatever state the part has."""
    link = services.propose_source(actor, part, ready(item))
    return services._close(approver, link, State.PROPOSED, State.APPROVED, "")
