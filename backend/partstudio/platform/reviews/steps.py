"""Sending, commenting and deciding. One set of steps for everything that is approved."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import IO, Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from partstudio.core.context import ai_client
from partstudio.core.errors import Conflict, Denied, Invalid, Missing
from partstudio.platform.audit.log import record
from partstudio.platform.files.pictures import StoredImage, store_image
from partstudio.platform.identity.access import holders, require
from partstudio.platform.identity.models import User
from partstudio.platform.reviews.models import (
    OPEN,
    Contributor,
    Entry,
    EntryImage,
    Reviewable,
    ReviewRequest,
    State,
    Step,
)
from partstudio.platform.reviews.workflow import (
    Evidence,
    Workflow,
    contribute,
    followers,
    is_own_work,
    reference,
    workflow_of,
)

FINAL = {State.APPROVED, State.REJECTED, State.DISCARDED}
MOST_IMAGES = 10  # with one step or comment

type Images = Sequence[StoredImage]


def read_images(uploads: Sequence[IO[bytes]]) -> Images:
    """Store the images for a step. Call it before the step, which must not wait for them."""
    if len(uploads) > MOST_IMAGES:
        raise Invalid(fields={"images": f"Add at most {MOST_IMAGES} images."})
    found = []
    for number, upload in enumerate(uploads, 1):
        try:
            found.append(store_image(upload))
        except Invalid as error:
            raise Invalid(fields={"images": f"Image {number}: {error}"}) from error
    return found


def _write(
    actor: User,
    subject: Reviewable,
    step: Step,
    *,
    text: str = "",
    images: Images = (),
    person: User | None = None,
    evidence: Evidence | None = None,
) -> Entry:
    """Add the step to the conversation and to the audit log."""
    text = text.strip()
    if len(text) > 4000:
        raise Invalid(fields={"text": "Use at most 4000 characters."})
    entry = Entry.objects.create(
        **reference(subject), step=step, author=actor, text=text, via=ai_client.get(), person=person
    )
    EntryImage.objects.bulk_create(
        EntryImage(
            entry=entry,
            position=number,
            file=image.file,
            preview=image.preview,
            width=image.width,
            height=image.height,
        )
        for number, image in enumerate(images, 1)
    )
    if step == Step.COMMENT:
        return entry  # the conversation keeps it, and nothing else changed
    evidence = evidence or Evidence(after={"person": str(person)} if person else None)
    record(
        actor,
        f"{subject.AUDIT_TYPE}.{step.value}",
        subject,
        before=evidence.before,
        after=evidence.after,
        snapshot=evidence.snapshot,
        reason=text,
    )
    return entry


def _move(actor: User, subject: Reviewable, state: State, text: str) -> None:
    """Set the state of a locked record and save it."""
    subject.state = state
    if state == State.IN_REVIEW:
        subject.submitted_at = timezone.now()
    if state in FINAL:
        subject.decided_by, subject.decided_at = actor, timezone.now()
        subject.decision_note = text.strip()
    else:
        subject.decided_by, subject.decided_at, subject.decision_note = None, None, ""
    subject.save()


# --- The author's steps ----------------------------------------------------


def begin[T: Reviewable](actor: User, subject: T, *, in_review: bool = False, text: str = "") -> T:
    """Save a new record. Some kinds need no draft and wait for the decision at once."""
    subject.created_by = actor
    if in_review:
        subject.state, subject.submitted_at = State.IN_REVIEW, timezone.now()
    subject.save_checked()
    contribute(actor, subject)
    if in_review:
        _write(actor, subject, Step.SUBMITTED, text=text)
    return subject


@transaction.atomic
def submit[T: Reviewable](
    actor: User,
    subject: T,
    version: int | None,
    *,
    to: User | None = None,
    text: str = "",
    images: Images = (),
) -> T:
    """Send a draft for approval, to one person or to everyone who may approve it."""
    flow = workflow_of(subject)
    require(actor, flow.send)
    subject = flow.acquire(subject, version, State.DRAFT)
    _refuse_part_of_another(flow, subject)
    flow.check_ready(subject)
    _take_along(actor, subject, followers(subject), Step.SUBMITTED)
    _move(actor, subject, State.IN_REVIEW, text)
    _write(actor, subject, Step.SUBMITTED, text=text, images=images)
    if to:
        ask(actor, subject, to)
    flow.submitted(actor, subject, to)
    return subject


@transaction.atomic
def take_back[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str = "", images: Images = ()
) -> T:
    """Continue working on something that was already sent."""
    flow = workflow_of(subject)
    require(actor, flow.edit)
    subject = flow.acquire(subject, version, State.IN_REVIEW)
    if flow.goes_with:
        _refuse_part_of_another(flow, subject)
    _take_along(actor, subject, followers(subject), Step.TAKEN_BACK)
    _move(actor, subject, flow.taken_back_to, text)
    _write(actor, subject, Step.TAKEN_BACK, text=text, images=images)
    if flow.taken_back_to == State.DISCARDED:
        flow.ended(actor, subject, text)
    return subject


@transaction.atomic
def discard[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str, images: Images = ()
) -> T:
    """Give up a record that was never approved. It stays in the history."""
    flow = workflow_of(subject)
    require(actor, flow.edit)
    if not flow.can_discard:
        raise Conflict("This cannot be discarded.")
    if not text.strip():
        raise Invalid(fields={"text": "Say why you give it up."})
    subject = flow.acquire(subject, version, *OPEN)
    flow.check_discard(subject)
    _take_along(actor, subject, followers(subject), Step.DISCARDED)
    _move(actor, subject, State.DISCARDED, text)
    _write(actor, subject, Step.DISCARDED, text=text, images=images)
    flow.ended(actor, subject, text)
    return subject


@transaction.atomic
def restore[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str = "", images: Images = ()
) -> T:
    flow = workflow_of(subject)
    require(actor, flow.edit)
    if not flow.can_restore:
        raise Conflict("This cannot be restored.")
    subject = flow.acquire(subject, version, State.DISCARDED)
    _move(actor, subject, State.DRAFT, "")
    _write(actor, subject, Step.RESTORED, text=text, images=images)
    return subject


# --- The reviewer's steps --------------------------------------------------


def _refuse_part_of_another(flow: Workflow[Any], subject: Reviewable) -> None:
    if other := flow.belongs_to(subject):
        raise Conflict(f"This is decided together with {other}.")


def _why_not_decide(actor: User, subject: Reviewable, what: str = "this") -> str:
    if not actor.may(workflow_of(subject).decide):
        return f"You may not approve {what}."
    if is_own_work(actor, subject):
        return f"You worked on {what}, so someone else must approve it."
    return ""


def why_not_approve(actor: User, subject: Reviewable) -> str:
    """The reason why this person may not approve it, or nothing."""
    if reason := _why_not_decide(actor, subject) or workflow_of(subject).obstacle(actor, subject):
        return reason
    for follower in followers(subject):
        flow = workflow_of(follower)
        reason = _why_not_decide(actor, follower, str(follower)) or flow.obstacle(actor, follower)
        if reason:
            return reason
    return ""


# Where a record goes that takes a step together with another one.
_ALONG = {
    Step.SUBMITTED: State.IN_REVIEW,
    Step.TAKEN_BACK: State.DRAFT,
    Step.RETURNED: State.DRAFT,
    Step.APPROVED: State.APPROVED,
    Step.DISCARDED: State.DISCARDED,
}


def _take_along(actor: User, leader: Reviewable, along: Sequence[Reviewable], step: Step) -> None:
    """The followers take the same step. The conversation is that of the leader."""
    for follower in along:
        flow = workflow_of(follower)
        follower = flow.acquire(follower, None, *OPEN)
        if step in (Step.SUBMITTED, Step.APPROVED):
            try:
                flow.check_ready(follower)
            except Invalid as error:  # the person is on the page of the leader
                raise Invalid(f"{follower}: {error}", rows=error.rows) from error
        text = f"Together with {leader}"
        _move(actor, follower, _ALONG[step], text)
        evidence = flow.approved(actor, follower) if step == Step.APPROVED else None
        _write(actor, follower, step, text=text, evidence=evidence)
        if step == Step.DISCARDED:
            flow.ended(actor, follower, text)


@transaction.atomic
def approve[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str = "", images: Images = ()
) -> T:
    flow = workflow_of(subject)
    require(actor, flow.decide)
    subject = flow.acquire(subject, version, State.IN_REVIEW)
    _refuse_part_of_another(flow, subject)
    if reason := why_not_approve(actor, subject):
        raise Denied(reason)
    flow.check_ready(subject)
    along = followers(subject)  # afterwards it may no longer take anything along
    _move(actor, subject, State.APPROVED, text)
    evidence = flow.approved(actor, subject)
    _write(actor, subject, Step.APPROVED, text=text, images=images, evidence=evidence)
    _take_along(actor, subject, along, Step.APPROVED)
    _answered(actor, subject)
    return subject


@transaction.atomic
def send_back[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str, images: Images = ()
) -> T:
    """The author has to change something, or the record is rejected if it cannot be changed."""
    flow = workflow_of(subject)
    require(actor, flow.decide)
    rejects = flow.returned_to == State.REJECTED
    if not text.strip():
        message = "Say why it is rejected." if rejects else "Say what needs to change."
        raise Invalid(fields={"text": message})
    subject = flow.acquire(subject, version, State.IN_REVIEW)
    _refuse_part_of_another(flow, subject)
    if reason := _why_not_decide(actor, subject):
        raise Denied(reason)
    step = Step.REJECTED if rejects else Step.RETURNED
    if not rejects:
        _take_along(actor, subject, followers(subject), step)
    _move(actor, subject, flow.returned_to, text)
    _write(actor, subject, step, text=text, images=images)
    _answered(actor, subject)
    return subject


@transaction.atomic
def revoke[T: Reviewable](
    actor: User, subject: T, version: int | None, *, text: str, images: Images = ()
) -> T:
    """End an approval. Only for kinds that others do not build on."""
    flow = workflow_of(subject)
    require(actor, flow.decide)
    if not flow.can_revoke:
        raise Conflict("This approval cannot be taken back.")
    if not text.strip():
        raise Invalid(fields={"text": "Say why it is removed."})
    subject = flow.acquire(subject, version, State.APPROVED)
    _move(actor, subject, State.DISCARDED, text)
    _write(actor, subject, Step.REVOKED, text=text, images=images)
    flow.ended(actor, subject, text)
    return subject


def decide_along(actor: User, subject: Reviewable, step: Step, text: str) -> None:
    """Approve or discard a record with the one it belongs to, whose rules were checked."""
    states = {Step.APPROVED: State.APPROVED, Step.DISCARDED: State.DISCARDED}
    subject = workflow_of(subject).acquire(subject, None, State.IN_REVIEW)
    _move(actor, subject, states[step], text)
    _write(actor, subject, step, text=text)


# --- Everybody's steps -----------------------------------------------------


@transaction.atomic
def comment(actor: User, subject: Reviewable, text: str, images: Images = ()) -> Entry:
    require(actor, workflow_of(subject).view)
    if not text.strip() and not images:
        raise Invalid(fields={"text": "Write a comment or add an image first."})
    subject = _open(subject)
    entry = _write(actor, subject, Step.COMMENT, text=text, images=images)
    if subject.state == State.IN_REVIEW and why_not_approve(actor, subject):
        _answered(actor, subject)  # there is nothing else this person could do
    return entry


def _open[T: Reviewable](subject: T) -> T:
    subject = workflow_of(subject).lock(subject)
    if not subject.is_open:
        raise Conflict("This is already decided.")
    return subject


def _answered(actor: User, subject: Reviewable) -> None:
    ReviewRequest.objects.filter(**reference(subject), user=actor).update(
        answered_version=subject.version, answered_at=timezone.now()
    )


def may_ask(actor: User, workflow: Workflow[Any]) -> bool:
    rights = (workflow.edit, workflow.send, workflow.decide)
    return actor.may(workflow.view) and any(actor.may(right) for right in rights)


@dataclass(frozen=True)
class Candidates:
    approvers: list[User]
    others: list[User]  # they can only comment


def candidates(workflow: Workflow[Any], subject: Reviewable | None = None) -> Candidates:
    """Who can be asked to look at the record, or at a new one of this kind."""
    people = User.objects.filter(holders(workflow.view), is_active=True).distinct()
    if subject:
        people = people.exclude(_already_involved(subject))
    approvers = set(people.filter(holders(workflow.decide)).values_list("pk", flat=True))
    named = sorted(people, key=lambda person: str(person).casefold())
    return Candidates(
        [person for person in named if person.pk in approvers],
        [person for person in named if person.pk not in approvers],
    )


def _already_involved(subject: Reviewable) -> Q:
    """People who were asked before, and authors, because they may not approve their own work."""
    found = Q(pk__in=ReviewRequest.objects.filter(**reference(subject)).values("user"))
    if not settings.ALLOW_SELF_APPROVAL:
        found |= Q(pk__in=Contributor.objects.filter(**reference(subject)).values("user"))
    return found


@transaction.atomic
def ask(actor: User, subject: Reviewable, person: User) -> ReviewRequest:
    flow = workflow_of(subject)
    if not may_ask(actor, flow):
        raise Denied("You may not choose reviewers here.")
    subject = _open(subject)
    found = candidates(flow, subject)
    if person not in [*found.approvers, *found.others]:
        raise Conflict(f"{person} cannot review this or was already asked.")
    request = ReviewRequest.objects.create(**reference(subject), user=person, asked_by=actor)
    _write(actor, subject, Step.ASKED, person=person)
    return request


@transaction.atomic
def unask(actor: User, subject: Reviewable, person: User) -> None:
    if not may_ask(actor, workflow_of(subject)):
        raise Denied("You may not choose reviewers here.")
    subject = _open(subject)
    if not ReviewRequest.objects.filter(**reference(subject), user=person).delete()[0]:
        raise Missing(f"{person} was not asked.")
    _write(actor, subject, Step.UNASKED, person=person)
