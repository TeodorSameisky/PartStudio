"""What the first version called things, and what they are called now."""

from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import State, Step

STATES = {
    "draft": State.DRAFT,
    "waiting": State.IN_REVIEW,
    "in_review": State.IN_REVIEW,
    "proposed": State.IN_REVIEW,
    "approved": State.APPROVED,
    "released": State.APPROVED,
    "rejected": State.REJECTED,
    "withdrawn": State.DISCARDED,
    "discarded": State.DISCARDED,
    "removed": State.DISCARDED,
}

PRIVILEGES = {"cad.draft": Privilege.CAD_EDIT}

# The kind of item in the audit log.
TYPES = {
    "accounts.user": "user",
    "accounts.role": "role",
    "accounts.groupmapping": "group_mapping",
    "connections.connection": "connection",
    "connections.allowedprivilege": "connection_policy",
    "costs.exchangerate": "exchange_rate",
    "costs.quote": "offer",
    "costs.purchase": "purchase",
    "prices.provider": "price_provider",
    "parts.category": "category",
    "parts.numberreservation": "reservation",
    "parts.parameter": "parameter",
    "parts.part": "part",
    "parts.partrevision": "part_revision",
    "products.family": "product_family",
    "products.pcb": "pcb",
    "products.pcbrevision": "pcb_revision",
    "products.product": "product",
    "sources.approvedsource": "mpn_use",
    "sources.manufacturer": "manufacturer",
    "sources.manufacturerpart": "mpn",
}

# Actions that are steps of an approval. They are now named after the kind of item.
STEPS = {
    "review.assigned": Step.ASKED,
    "review.unassigned": Step.UNASKED,
    "revision.submitted": Step.SUBMITTED,
    "revision.taken_back": Step.TAKEN_BACK,
    "revision.returned": Step.RETURNED,
    "revision.approved": Step.APPROVED,
    "revision.withdrawn": Step.DISCARDED,
    "mpn.submitted": Step.SUBMITTED,
    "mpn.taken_back": Step.TAKEN_BACK,
    "mpn.returned": Step.RETURNED,
    "mpn.approved": Step.APPROVED,
    "mpn.discarded": Step.DISCARDED,
    "mpn.restored": Step.RESTORED,
    "source.proposed": Step.SUBMITTED,
    "source.withdrawn": Step.TAKEN_BACK,
    "source.rejected": Step.REJECTED,
    "source.approved": Step.APPROVED,
    "source.removed": Step.REVOKED,
    "pcb.submitted": Step.SUBMITTED,
    "pcb.taken_back": Step.TAKEN_BACK,
    "pcb.returned": Step.RETURNED,
    "pcb.released": Step.APPROVED,
    "pcb.discarded": Step.DISCARDED,
}

# All other actions with another name. The rest kept theirs.
ACTIONS = {
    "revision.started": "part_revision.started",
    "revision.edited": "part_revision.edited",
    "numbers.reserved": "reservation.created",
    "numbers.closed": "reservation.closed",
    "numbers.released": "reservation.deleted",
    "family.created": "product_family.created",
    "family.changed": "product_family.changed",
    "pcb.revision_started": "pcb_revision.started",
    "pcb.revision_changed": "pcb_revision.edited",
    "pcb.bom_uploaded": "pcb_revision.bom_uploaded",
    "pcb.bom_downloaded": "pcb_revision.bom_downloaded",
    "pcb.file_added": "pcb_revision.file_added",
    "pcb.file_removed": "pcb_revision.file_removed",
    "quote.added": "offer.added",
    "quote.imported": "offer.imported",
    "quote.removed": "offer.removed",
    "provider.changed": "price_provider.changed",
    "rate.changed": "exchange_rate.changed",
    "connection.policy_changed": "connection_policy.changed",
    "user.avatar_set": "user.picture_set",
    "user.avatar_removed": "user.picture_removed",
}

# These kept the whole content as evidence in the place of a change.
COPIES = {"revision.started", "revision.approved", "pcb.released"}


def action(old: str, entity_type: str) -> str:
    kind = TYPES.get(entity_type, entity_type)
    if old in STEPS:
        return f"{kind}.{STEPS[old].value}"
    if old == "review.done":  # from before a comment counted as an answer
        return f"{kind}.reviewed"
    return ACTIONS.get(old, old)
