"""Sending, commenting and deciding. One set of steps for everything that is approved."""

from collections.abc import Callable
from dataclasses import dataclass
from operator import attrgetter

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import RolePrivilege, User
from accounts.privileges import Privilege
from accounts.services import require
from audit.history import about
from audit.models import AuditEvent, record
from parts import services as parts
from parts.models import PartRevision
from products import services as products
from products.models import PcbRevision
from reviews.models import Comment, Reviewer
from sources import services as sources
from sources.models import ApprovedSource, ManufacturerPart


@dataclass(frozen=True)
class Kind:
    slug: str
    model: type
    field: str  # on Reviewer and Comment
    view: Privilege
    write: Privilege  # may take it back
    send_right: Privilege | None  # None: it waits from the start
    approve_right: Privilege
    waiting: str
    submit: Callable | None
    take_back: Callable
    approve: Callable
    send_back: Callable
    approve_label: str = "Approve"
    return_label: str = "Return"
    discard: Callable | None = None  # needs the same right as writing
    discard_label: str = "Discard"

    @property
    def open(self):
        """States in which people can comment and be asked."""
        return (self.waiting, "draft") if self.send_right else (self.waiting,)


KINDS = {
    kind.slug: kind
    for kind in (
        Kind(
            slug="part",
            model=PartRevision,
            field="part_revision",
            view=Privilege.PART_VIEW,
            write=Privilege.PART_DRAFT,
            send_right=Privilege.PART_SUBMIT,
            approve_right=Privilege.PART_APPROVE,
            waiting=PartRevision.State.IN_REVIEW,
            submit=parts.submit,
            take_back=parts.take_back,
            approve=parts.approve,
            send_back=parts.return_for_changes,
            discard=parts.withdraw,
            discard_label="Withdraw",
        ),
        Kind(
            slug="mpn",
            model=ManufacturerPart,
            field="manufacturer_part",
            view=Privilege.PART_VIEW,
            write=Privilege.SOURCE_DRAFT,
            send_right=Privilege.SOURCE_DRAFT,
            approve_right=Privilege.SOURCE_APPROVE,
            waiting=ManufacturerPart.State.WAITING,
            submit=sources.submit_mpn,
            take_back=sources.take_back_mpn,
            approve=sources.approve_mpn,
            send_back=sources.return_mpn,
            discard=sources.discard_mpn,
        ),
        Kind(
            slug="use",  # of an MPN in a part. It never changes, so it has no version.
            model=ApprovedSource,
            field="source",
            view=Privilege.PART_VIEW,
            write=Privilege.SOURCE_DRAFT,
            send_right=None,
            approve_right=Privilege.SOURCE_APPROVE,
            waiting=ApprovedSource.State.PROPOSED,
            submit=None,
            take_back=lambda actor, link, version: sources.withdraw_source(actor, link),
            approve=lambda actor, link, version, note: sources.approve_source(
                actor, link, note=note
            ),
            send_back=lambda actor, link, version, note: sources.reject_source(
                actor, link, note=note
            ),
            return_label="Reject",
        ),
        Kind(
            slug="pcb",
            model=PcbRevision,
            field="pcb_revision",
            view=Privilege.PRODUCT_VIEW,
            write=Privilege.PRODUCT_EDIT,
            send_right=Privilege.PRODUCT_EDIT,
            approve_right=Privilege.PRODUCT_RELEASE,
            waiting=PcbRevision.State.WAITING,
            submit=products.submit_revision,
            take_back=products.take_back_revision,
            approve=products.release,
            send_back=products.return_revision,
            approve_label="Release",
            discard=products.discard_revision,
        ),
    )
}

# What the conversation shows beside the comments. Everything else is in the history.
STEPS = [
    "review.assigned",
    "review.unassigned",
    "review.done",  # no longer recorded
    "revision.submitted",
    "revision.taken_back",
    "revision.returned",
    "revision.approved",
    "revision.withdrawn",
    "mpn.submitted",
    "mpn.taken_back",
    "mpn.returned",
    "mpn.approved",
    "mpn.discarded",
    "mpn.restored",
    "source.proposed",
    "source.withdrawn",
    "source.rejected",
    "source.approved",
    "source.removed",
    "pcb.submitted",
    "pcb.taken_back",
    "pcb.returned",
    "pcb.released",
    "pcb.discarded",
]
# The newest of these says how an open item got its state.
MOVES = [
    step for step in STEPS if step.endswith(("submitted", "taken_back", "returned", "proposed"))
]


def kind_of(subject):
    return next(kind for kind in KINDS.values() if isinstance(subject, kind.model))


def is_open(subject):
    return subject.state in kind_of(subject).open


def is_waiting(subject):
    return subject.state == kind_of(subject).waiting


def version_of(subject):
    return getattr(subject, "version", 1)


def may_ask(actor, subject):
    kind = kind_of(subject)
    rights = {kind.write, kind.send_right, kind.approve_right}
    return kind.view in actor.privileges and bool(rights & set(actor.privileges))


def why_not(actor, subject):
    """Why this person may not approve it, or nothing."""
    kind = kind_of(subject)
    if kind.approve_right not in actor.privileges:
        return "You may not approve this."
    if isinstance(subject, PartRevision):
        return parts.why_not(actor, subject)
    if isinstance(subject, ManufacturerPart) and not sources.may_decide_mpn(actor, subject):
        return "You worked on this MPN, so someone else must approve it."
    if isinstance(subject, PcbRevision) and not products.may_decide(actor, subject):
        return "You worked on this revision, so someone else must release it."
    if isinstance(subject, ApprovedSource):
        if not sources.may_decide(actor, subject):
            return "You proposed this, so someone else must approve it."
        if subject.manufacturer_part.state != ManufacturerPart.State.APPROVED:
            return "The MPN itself is not approved yet."
    return ""


def may_return(actor, subject):
    if isinstance(subject, PartRevision):
        return parts.may_return(actor, subject)
    if isinstance(subject, ApprovedSource):
        return sources.may_decide(actor, subject)
    return not why_not(actor, subject)


def _workers(subject):
    """People who may not approve this, because it is their own work."""
    if settings.ALLOW_SELF_APPROVAL:
        return []
    if isinstance(subject, ApprovedSource):
        return [subject.proposed_by_id]
    return list(subject.editors.values_list("pk", flat=True))


def candidates(kind, subject=None):
    """Who can be asked, as (those who may approve, those who can only comment)."""

    def holders(privilege):
        granted = RolePrivilege.objects.filter(privilege=privilege)
        return Q(is_superuser=True) | Q(assignments__role__in=granted.values("role"))

    people = User.objects.filter(is_active=True)
    if subject:
        people = people.exclude(pk__in=_workers(subject))
        people = people.exclude(pk__in=subject.reviewers.values("user"))
    people = people.filter(holders(kind.view)).distinct()
    approvers = set(people.filter(holders(kind.approve_right)).values_list("pk", flat=True))
    people = sorted(people, key=lambda person: str(person).casefold())
    return (
        [person for person in people if person.pk in approvers],
        [person for person in people if person.pk not in approvers],
    )


def _lock(subject):
    subject = type(subject).objects.select_for_update().get(pk=subject.pk)
    if not is_open(subject):
        raise ValidationError("This is already decided.")
    return subject


@transaction.atomic
def ask(actor, subject, user):
    if not may_ask(actor, subject):
        raise PermissionDenied("You may not choose reviewers here.")
    subject = _lock(subject)
    if user not in [x for group in candidates(kind_of(subject), subject) for x in group]:
        raise ValidationError(f"{user} cannot review this or was already asked.")
    reviewer = Reviewer.objects.create(
        **{kind_of(subject).field: subject}, user=user, assigned_by=actor
    )
    record(actor, "review.assigned", subject, after={"reviewer": str(user)})
    return reviewer


@transaction.atomic
def unask(actor, reviewer):
    subject = reviewer.subject
    if not may_ask(actor, subject):
        raise PermissionDenied("You may not choose reviewers here.")
    subject = _lock(subject)
    if Reviewer.objects.filter(pk=reviewer.pk).delete()[0]:
        record(actor, "review.unassigned", subject, before={"reviewer": str(reviewer.user)})


@transaction.atomic
def send(actor, subject, version, *, to=None, text=""):
    """Send a draft for approval, to one person or to everyone who may approve it."""
    subject = kind_of(subject).submit(actor, subject, version)
    if to:
        ask(actor, subject, to)
    if text.strip():
        comment(actor, subject, text)
    return subject


@transaction.atomic
def comment(actor, subject, text):
    kind = kind_of(subject)
    require(actor, kind.view)
    if not text.strip():
        raise ValidationError("Write a comment first.")
    subject = _lock(subject)
    entry = Comment(**{kind.field: subject}, author=actor, text=text.strip())
    entry.full_clean()
    entry.save()
    if is_waiting(subject) and why_not(actor, subject):
        _finish(actor, subject)  # there is nothing else this person could do
    return entry


@transaction.atomic
def approve(actor, subject, version, *, text=""):
    done = kind_of(subject).approve(actor, subject, version, note=text.strip())
    _finish(actor, subject)
    return done


@transaction.atomic
def send_back(actor, subject, version, *, text):
    done = kind_of(subject).send_back(actor, subject, version, note=text.strip())
    _finish(actor, subject)
    return done


def _finish(actor, subject):
    now = {"done_version": version_of(subject), "done_at": timezone.now()}
    subject.reviewers.filter(user=actor).update(**now)


# --- For the pages ---------------------------------------------------------


def pending(subject):
    """People who were asked and have not answered this version."""
    if not is_waiting(subject):
        return []
    people = subject.reviewers.select_related("user")
    return [r for r in people if (r.done_version or 0) < version_of(subject)]


def last_moves(subjects):
    """By item: the event that made it a draft or sent it."""
    wanted = Q(pk__in=[])
    for kind in KINDS.values():
        wanted |= about([item for item in subjects if isinstance(item, kind.model)])
    events = AuditEvent.objects.filter(wanted, action__in=MOVES).select_related("actor")
    return {event.entity_id: event for event in events.order_by("at")}


def returned(subject):
    """The event with the reason, if this draft came back from a reviewer."""
    move = last_moves([subject]).get(str(subject.pk)) if is_open(subject) else None
    return move if move and move.action.endswith("returned") else None


def panel(user, subject):
    """Everything the review page needs around the changes."""
    kind, waiting = kind_of(subject), is_waiting(subject)
    draft = is_open(subject) and not waiting
    asking = is_open(subject) and may_ask(user, subject)
    may_send = draft and kind.send_right in user.privileges
    approvers, others = candidates(kind, subject) if asking else ([], [])
    reason = why_not(user, subject) if waiting else ""
    return {
        "kind": kind,
        "subject": subject,
        "version": version_of(subject),
        "open": is_open(subject),
        "waiting": waiting,
        "pending": pending(subject),
        "reviewers": subject.reviewers.select_related("user") if asking else [],
        "returned": returned(subject),
        "asking": asking and waiting,
        "approvers": [person for person in approvers if person != user],
        "others": [person for person in others if person != user],
        "may_send": may_send,
        "may_approve": waiting and not reason,
        "may_return": waiting and may_return(user, subject),
        "may_discard": is_open(subject) and kind.discard and kind.write in user.privileges,
        "may_take_back": waiting and kind.write in user.privileges,
        "why_not": reason if kind.approve_right in user.privileges else "",
        "talk": conversation(subject),
    }


def conversation(subject):
    """Comments and recorded steps in the order they happened."""
    events = AuditEvent.objects.filter(about([subject]), action__in=STEPS).select_related("actor")
    for entry in events:
        entry.who = ((entry.after or entry.before) or {}).get("reviewer", "")
    return sorted([*subject.comments.select_related("author"), *events], key=attrgetter("at"))


def with_comments(queryset):
    # Counting drops the usual order of the model, so it is stated again.
    counted = queryset.annotate(comment_count=Count("comments", distinct=True))
    return counted.order_by(*queryset.model._meta.ordering)


def _related(kind, queryset):
    names = {
        "part": ["part"],
        "mpn": ["manufacturer"],
        "use": ["part", "manufacturer_part__manufacturer"],
        "pcb": ["pcb"],
    }
    return queryset.select_related(*names[kind.slug])


def asked_of(user):
    """Requests this person has not answered yet."""
    wanted = Q(pk__in=[])
    for kind in KINDS.values():
        if kind.view in user.privileges:
            wanted |= Q(**{f"{kind.field}__state": kind.waiting})
    now = Coalesce(
        "part_revision__version", "manufacturer_part__version", "pcb_revision__version", Value(1)
    )
    due = Q(done_version=None) | Q(done_version__lt=F("now"))
    found = user.reviews.annotate(now=now).filter(wanted, due)
    return found.exclude(source__in=sources.all_decided_with_a_part()).exclude(
        # The MPN itself comes first.
        source__in=ApprovedSource.objects.exclude(
            manufacturer_part__state=ManufacturerPart.State.APPROVED
        )
    )


def _decidable(user, kind):
    """What waits and this person may approve. Says for each whether someone was asked."""
    found = kind.model.objects.filter(state=kind.waiting)
    if kind.approve_right not in user.privileges or kind.view not in user.privileges:
        found = found.none()
    own_too = settings.ALLOW_SELF_APPROVAL
    if kind.slug != "use" and not own_too:
        found = found.exclude(editors=user)
    if kind.slug == "use":
        found = found.exclude(pk__in=sources.all_decided_with_a_part())
        found = found.filter(manufacturer_part__state=ManufacturerPart.State.APPROVED)
        if not own_too:
            found = found.exclude(proposed_by=user)
    if kind.slug == "part":
        new = ApprovedSource.objects.filter(state=ApprovedSource.State.PROPOSED)
        if Privilege.SOURCE_APPROVE in user.privileges:
            early = ~Q(manufacturer_part__state=ManufacturerPart.State.APPROVED)
            new = new.filter(early if own_too else early | Q(proposed_by=user))
        found = found.exclude(part__in=new.values("part"))
    version = Value(1) if kind.slug == "use" else OuterRef("version")
    asked = Reviewer.objects.filter(**{kind.field: OuterRef("pk")})
    asked = asked.filter(Q(done_version=None) | Q(done_version__lt=version))
    return found.annotate(asked=Exists(asked))


def waiting_for(user):
    """What this person should decide or comment on: requests to them come first."""
    requests = asked_of(user).order_by("assigned_at").select_related(*Reviewer.SUBJECT_PATHS)
    return [request.subject for request in requests] + _listed(user, asked=False)


def waiting_for_others(user):
    """What this person could decide too, although someone else was asked."""
    mine = {request.subject.pk for request in asked_of(user)}
    return [item for item in _listed(user, asked=True) if item.pk not in mine]


def _listed(user, *, asked):
    return [
        item
        for kind in KINDS.values()
        for item in _related(kind, _decidable(user, kind).filter(asked=asked))[:50]
    ]


def count_waiting_for(user):
    free = (_decidable(user, kind).filter(asked=False).count() for kind in KINDS.values())
    return asked_of(user).count() + sum(free)


def own_work(user):
    """Open work of this person: drafts, returned and sent."""
    own = {slug: Q(proposed_by=user) if slug == "use" else Q(editors=user) for slug in KINDS}
    rows = []
    for slug, mine in own.items():
        kind = KINDS[slug]
        found = kind.model.objects.filter(mine, state__in=kind.open)
        if slug == "use":
            found = found.exclude(pk__in=sources.all_decided_with_a_part())
        rows += _related(kind, found)[:50]
    return rows
