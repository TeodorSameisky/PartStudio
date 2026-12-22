"""Assigning reviewers and commenting. One set of rules for everything that is approved."""

from dataclasses import dataclass
from operator import attrgetter

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, F, Q, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import RolePrivilege, User
from accounts.privileges import Privilege
from accounts.services import require
from audit.history import about
from audit.models import AuditEvent, record
from parts.models import PartRevision
from parts.services import Outdated
from products.models import PcbRevision
from reviews.models import Comment, Reviewer
from sources.models import ApprovedSource


@dataclass(frozen=True)
class Kind:
    slug: str
    model: type
    field: str  # on Reviewer and Comment
    view: Privilege
    approve: Privilege
    assign: tuple  # any of these may choose reviewers
    open: tuple  # states in which people can comment and be assigned
    waiting: tuple  # states in which reviewers are expected to act


KINDS = {
    kind.slug: kind
    for kind in (
        Kind(
            "part",
            PartRevision,
            "part_revision",
            Privilege.PART_VIEW,
            Privilege.PART_APPROVE,
            (Privilege.PART_DRAFT, Privilege.PART_SUBMIT, Privilege.PART_APPROVE),
            PartRevision.OPEN,
            (PartRevision.State.IN_REVIEW,),
        ),
        Kind(
            "mpn",
            ApprovedSource,
            "source",
            Privilege.PART_VIEW,
            Privilege.SOURCE_APPROVE,
            (Privilege.SOURCE_DRAFT, Privilege.SOURCE_APPROVE),
            (ApprovedSource.State.PROPOSED,),
            (ApprovedSource.State.PROPOSED,),
        ),
        Kind(
            "pcb",
            PcbRevision,
            "pcb_revision",
            Privilege.PRODUCT_VIEW,
            Privilege.PRODUCT_RELEASE,
            (Privilege.PRODUCT_EDIT, Privilege.PRODUCT_RELEASE),
            (PcbRevision.State.DRAFT,),
            (PcbRevision.State.DRAFT,),
        ),
    )
}


def kind_of(subject):
    return next(kind for kind in KINDS.values() if isinstance(subject, kind.model))


def is_open(subject):
    return subject.state in kind_of(subject).open


def is_waiting(subject):
    return subject.state in kind_of(subject).waiting


def version_of(subject):
    return getattr(subject, "version", 1)  # an MPN proposal never changes


def may_assign(actor, subject):
    kind = kind_of(subject)
    return kind.view in actor.privileges and any(p in actor.privileges for p in kind.assign)


def _workers(subject):
    """People who may not approve this, because it is their own work."""
    if settings.ALLOW_SELF_APPROVAL or isinstance(subject, PcbRevision):
        return []
    if isinstance(subject, ApprovedSource):
        return [subject.proposed_by_id]
    return list(subject.editors.values_list("pk", flat=True))


def candidates(subject):
    """Who can be asked, as (those who may approve, those who can only review)."""
    kind = kind_of(subject)

    def holders(privilege):
        granted = RolePrivilege.objects.filter(privilege=privilege)
        return Q(is_superuser=True) | Q(assignments__role__in=granted.values("role"))

    people = User.objects.filter(is_active=True).exclude(pk__in=_workers(subject))
    people = people.exclude(pk__in=subject.reviewers.values("user"))
    people = people.filter(holders(kind.view)).distinct()
    approvers = set(people.filter(holders(kind.approve)).values_list("pk", flat=True))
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
def assign(actor, subject, user):
    if not may_assign(actor, subject):
        raise PermissionDenied("You may not choose reviewers here.")
    subject = _lock(subject)
    if user not in [person for group in candidates(subject) for person in group]:
        raise ValidationError(f"{user} cannot review this or was already asked.")
    reviewer = Reviewer.objects.create(
        **{kind_of(subject).field: subject}, user=user, assigned_by=actor
    )
    record(actor, "review.assigned", subject, after={"reviewer": str(user)})
    return reviewer


@transaction.atomic
def unassign(actor, reviewer):
    subject = reviewer.subject
    if not may_assign(actor, subject):
        raise PermissionDenied("You may not choose reviewers here.")
    subject = _lock(subject)
    if Reviewer.objects.filter(pk=reviewer.pk).delete()[0]:
        record(actor, "review.unassigned", subject, before={"reviewer": str(reviewer.user)})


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
    return entry


@transaction.atomic
def finish(actor, subject, version, *, text=""):
    """An asked person reports that they reviewed the version they saw."""
    require(actor, kind_of(subject).view)
    subject = _lock(subject)
    if version_of(subject) != version or not is_waiting(subject):
        raise Outdated()
    reviewer = subject.reviewers.filter(user=actor).first()
    if reviewer is None:
        raise PermissionDenied("You were not asked to review this.")
    if text.strip():
        comment(actor, subject, text)
    reviewer.done_version, reviewer.done_at = version, timezone.now()
    reviewer.save(update_fields=["done_version", "done_at"])
    record(actor, "review.done", subject)
    return reviewer


# --- For the pages ---------------------------------------------------------


def panel(user, subject):
    """Everything the review panel shows."""
    # The decision itself counts as one more version.
    version = version_of(subject)
    final = version if is_open(subject) or not hasattr(subject, "version") else version - 1
    reviewers = list(subject.reviewers.select_related("user"))
    for reviewer in reviewers:
        reviewer.done = reviewer.done_version == final
    mine = next((r for r in reviewers if r.user_id == user.pk), None)
    assigning = is_open(subject) and may_assign(user, subject)
    approvers, others = candidates(subject) if assigning else ([], [])
    return {
        "kind": kind_of(subject).slug,
        "subject": subject,
        "version": version,
        "open": is_open(subject),
        "reviewers": reviewers,
        "may_finish": bool(mine and not mine.done and is_waiting(subject)),
        "assigning": assigning,
        "approvers": approvers,
        "others": others,
        "talk": conversation(subject),
    }


def conversation(subject):
    """Comments and recorded steps in the order they happened."""
    events = AuditEvent.objects.filter(about([subject])).select_related("actor")
    talk = [*subject.comments.select_related("author"), *events]
    for entry in events:
        entry.note = "" if entry.action == "revision.edited" else entry.reason
        entry.who = ((entry.after or entry.before) or {}).get("reviewer", "")
    return sorted(talk, key=attrgetter("at"))


def with_comments(queryset):
    # Counting drops the usual order of the model, so it is stated again.
    counted = queryset.annotate(comment_count=Count("comments", distinct=True))
    return counted.order_by(*queryset.model._meta.ordering)


def _in_states(name):
    wanted = Q()
    for kind in KINDS.values():
        wanted |= Q(**{f"{kind.field}__state__in": getattr(kind, name)})
    return wanted


def assigned_to(user):
    """Reviews this person was asked for and has not done yet."""
    allowed = Q(pk__in=[])
    for kind in KINDS.values():
        if kind.view in user.privileges:
            allowed |= Q(**{f"{kind.field}__isnull": False})
    now = Coalesce("part_revision__version", "pcb_revision__version", Value(1))
    due = Q(done_version=None) | Q(done_version__lt=F("now"))
    return user.reviews.annotate(now=now).filter(_in_states("waiting"), allowed, due)


def unassigned(user):
    """What this person may decide and nobody was asked to review."""
    rows = []
    for kind in (KINDS["part"], KINDS["mpn"]):  # a PCB draft does not say it is ready
        if kind.approve in user.privileges:
            found = kind.model.objects.filter(state__in=kind.waiting, reviewers=None)
            rows += [item for item in found[:50] if user.pk not in _workers(item)]
    return rows


def started_by(user):
    """Own work that waits for an answer, or was returned."""
    State = PartRevision.State
    parts = PartRevision.objects.filter(editors=user).filter(
        Q(state=State.IN_REVIEW) | Q(state=State.DRAFT, decided_at__isnull=False)
    )
    links = ApprovedSource.objects.filter(proposed_by=user, state=ApprovedSource.State.PROPOSED)
    parts = with_comments(parts).select_related("part")
    links = with_comments(links).select_related("part", "manufacturer_part__manufacturer")
    return [*parts[:50], *links[:50]]
