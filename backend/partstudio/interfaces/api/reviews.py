"""Approval: the inbox, and everything that people do with one record that is reviewed.

It works the same for every kind of record. What changed in a record is a separate operation of
its kind, for example `GET /part-revisions/{id}`.
"""

from collections.abc import Iterable, Mapping
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from django.http import FileResponse, HttpResponse
from ninja import File, Form, Router, UploadedFile
from pydantic import BaseModel

from partstudio.core.models import get
from partstudio.interfaces import links
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person, person_or_none
from partstudio.interfaces.api.files import content_of, send_image
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.reviews import inbox, steps
from partstudio.platform.reviews.models import (
    Entry,
    EntryImage,
    Reviewable,
    ReviewRequest,
    State,
    Step,
)
from partstudio.platform.reviews.workflow import (
    Workflow,
    clients_of,
    followers,
    reference,
    workflow_named,
    workflow_of,
)

router = Router(tags=["Reviews"])


class Move(BaseModel):
    """How an open record got its state, for example that it was returned, and why."""

    step: Step
    at: datetime
    by: PersonRef
    text: str


def move(entry: Entry | None) -> Move | None:
    if entry is None:
        return None
    return Move(step=Step(entry.step), at=entry.at, by=person(entry.author), text=entry.text)


class ReviewRef(BaseModel):
    kind: str
    id: UUID
    name: str
    state: State
    link: str  # to the review page


def review_ref(subject: Reviewable) -> ReviewRef:
    kind = workflow_of(subject).kind
    return ReviewRef(
        kind=kind,
        id=subject.pk,
        name=str(subject),
        state=State(subject.state),
        link=links.review(kind, subject.pk),
    )


# --- Inbox -----------------------------------------------------------------


class ReviewItem(ReviewRef):
    about: str
    asked: bool  # this person was asked by name
    since: datetime
    move: Move | None


class Inbox(BaseModel):
    waiting: list[ReviewItem]  # this person should decide or comment
    others: list[ReviewItem]  # they could decide, but someone else was asked
    own: list[ReviewItem]  # their open work


def _item(found: inbox.Item) -> ReviewItem:
    subject = found.subject
    return ReviewItem(
        **dict(review_ref(subject)),
        about=found.workflow.about(subject),
        asked=found.asked,
        since=subject.submitted_at or subject.created_at,
        move=move(found.move),
    )


@router.get("/reviews", response=Inbox)
def get_inbox(request: Request) -> Inbox:
    found = inbox.inbox(request.user)
    return Inbox(
        waiting=[_item(item) for item in found.waiting],
        others=[_item(item) for item in found.others],
        own=[_item(item) for item in found.own],
    )


class ReviewCount(BaseModel):
    waiting: int


@router.get("/reviews/count", response=ReviewCount)
def count_reviews(request: Request) -> ReviewCount:
    """For the number in the navigation."""
    return ReviewCount(waiting=inbox.count_waiting(request.user))


# --- One record ------------------------------------------------------------


class ReviewOptions(BaseModel):
    """What this person can do now."""

    send: bool
    take_back: bool
    approve: bool
    send_back: bool
    discard: bool
    restore: bool
    revoke: bool
    comment: bool
    ask: bool
    obstacle: str  # why an approver may not approve this one


class Reviewer(BaseModel):
    """Somebody who was asked to look at it."""

    person: PersonRef
    answered_at: datetime | None
    pending: bool  # has not answered the current version


class ConversationImage(BaseModel):
    id: UUID
    width: int
    height: int


class ConversationEntry(BaseModel):
    id: UUID
    step: Step
    at: datetime
    author: PersonRef
    via: str  # the AI client that wrote it in the name of the author, usually none
    text: str
    images: list[ConversationImage]
    person: PersonRef | None  # who was asked


class ReviewPanel(BaseModel):
    kind: str
    id: UUID
    name: str
    about: str
    item: str  # the page of the item itself
    state: State
    version: int  # send it with every step
    created_by: PersonRef
    ai_clients: list[str]  # that helped to write it
    submitted_at: datetime | None
    decided_at: datetime | None
    decided_by: PersonRef | None
    decision_note: str
    move: Move | None
    options: ReviewOptions
    decided_with: ReviewRef | None  # its decision includes this record, so open that one
    along: list[ReviewRef]  # records that this decision includes
    reviewers: list[Reviewer]
    conversation: list[ConversationEntry]


def _find(user: User, kind: str, pk: UUID) -> Reviewable:
    flow = workflow_named(kind)
    require(user, flow.view)
    people = flow.shown().select_related("created_by", "decided_by")
    subject: Reviewable = get(people, pk=pk)
    return subject


def _reviewer(request: ReviewRequest, subject: Reviewable) -> Reviewer:
    late = (request.answered_version or 0) < subject.version
    return Reviewer(
        person=person(request.user),
        answered_at=request.answered_at,
        pending=late and subject.state == State.IN_REVIEW,
    )


def _entry(entry: Entry) -> ConversationEntry:
    return ConversationEntry(
        id=entry.pk,
        step=Step(entry.step),
        at=entry.at,
        author=person(entry.author),
        via=entry.via,
        text=entry.text,
        images=[
            ConversationImage(id=image.pk, width=image.width, height=image.height)
            for image in entry.images.all()
        ],
        person=person_or_none(entry.person),
    )


def panel(user: User, subject: Reviewable) -> ReviewPanel:
    flow, can = workflow_of(subject), inbox.options(user, subject)
    return ReviewPanel(
        kind=flow.kind,
        id=subject.pk,
        name=str(subject),
        about=flow.about(subject),
        item=links.of_subject(subject),
        state=State(subject.state),
        version=subject.version,
        created_by=person(subject.created_by),
        ai_clients=clients_of(subject),
        submitted_at=subject.submitted_at,
        decided_at=subject.decided_at,
        decided_by=person_or_none(subject.decided_by),
        decision_note=subject.decision_note,
        move=move(inbox.last_move(subject)) if subject.is_open else None,
        options=ReviewOptions(
            send=can.send,
            take_back=can.take_back,
            approve=can.approve,
            send_back=can.send_back,
            discard=can.discard,
            restore=can.restore,
            revoke=can.revoke,
            comment=can.comment,
            ask=can.ask,
            obstacle=can.obstacle,
        ),
        decided_with=review_ref(can.decided_with) if can.decided_with else None,
        along=[review_ref(one) for one in followers(subject)] if subject.is_open else [],
        reviewers=[_reviewer(request, subject) for request in inbox.requests_for(subject)],
        conversation=[_entry(entry) for entry in inbox.conversation(subject)],
    )


@router.get("/reviews/{kind}/{uuid:subject_id}", response=ReviewPanel)
def get_review(request: Request, kind: str, subject_id: UUID) -> ReviewPanel:
    return panel(request.user, _find(request.user, kind, subject_id))


@router.get("/reviews/{kind}/{uuid:subject_id}/images/{uuid:image_id}", response={200: None})
def get_review_image(
    request: Request, kind: str, subject_id: UUID, image_id: UUID, small: bool = False
) -> FileResponse:
    """An image of the conversation. It never changes, so browsers may keep it."""
    entries = Entry.objects.filter(**reference(_find(request.user, kind, subject_id)))
    images = EntryImage.objects.select_related("file", "preview")
    image = get(images, pk=image_id, entry__in=entries)
    return send_image(image.preview if small else image.file)


# --- Steps -----------------------------------------------------------------


class ReviewAction(StrEnum):
    SUBMIT = "submit"
    TAKE_BACK = "take_back"
    APPROVE = "approve"
    SEND_BACK = "send_back"
    DISCARD = "discard"
    RESTORE = "restore"
    REVOKE = "revoke"


class ReviewStep(BaseModel):
    action: ReviewAction
    version: int  # what the person has seen
    text: str = ""
    to: UUID | None = None  # only when submitting: one person, or everyone who can approve


def _someone(pk: UUID | None) -> User | None:
    return get(User, pk=pk) if pk else None


class _Step(Protocol):
    def __call__(
        self, actor: User, subject: Any, version: int, *, text: str, images: steps.Images
    ) -> Reviewable: ...


_STEPS: Mapping[ReviewAction, _Step] = {
    ReviewAction.TAKE_BACK: steps.take_back,
    ReviewAction.APPROVE: steps.approve,
    ReviewAction.SEND_BACK: steps.send_back,
    ReviewAction.DISCARD: steps.discard,
    ReviewAction.RESTORE: steps.restore,
    ReviewAction.REVOKE: steps.revoke,
}


@router.post("/reviews/{kind}/{uuid:subject_id}/steps", response=ReviewPanel)
def take_step(
    request: Request,
    kind: str,
    subject_id: UUID,
    data: Form[ReviewStep],
    images: File[list[UploadedFile]] = [],  # noqa: B006  # only read
) -> ReviewPanel:
    user, subject = request.user, _find(request.user, kind, subject_id)
    found = steps.read_images([content_of(image) for image in images])
    if data.action == ReviewAction.SUBMIT:
        to = _someone(data.to)
        steps.submit(user, subject, data.version, to=to, text=data.text, images=found)
    else:
        _STEPS[data.action](user, subject, data.version, text=data.text, images=found)
    return panel(user, _find(user, kind, subject_id))


class NewComment(BaseModel):
    text: str = ""  # an image can say enough


@router.post("/reviews/{kind}/{uuid:subject_id}/comments", response=ReviewPanel)
def add_comment(
    request: Request,
    kind: str,
    subject_id: UUID,
    data: Form[NewComment],
    images: File[list[UploadedFile]] = [],  # noqa: B006  # only read
) -> ReviewPanel:
    user, subject = request.user, _find(request.user, kind, subject_id)
    found = steps.read_images([content_of(image) for image in images])
    steps.comment(user, subject, data.text, found)
    return panel(user, _find(user, kind, subject_id))


# --- Asking people ---------------------------------------------------------


class ReviewCandidates(BaseModel):
    approvers: list[PersonRef]
    others: list[PersonRef]  # they can only comment


def _candidates(
    user: User, flow: Workflow[Any], subject: Reviewable | None = None
) -> ReviewCandidates:
    require(user, flow.view)
    found = steps.candidates(flow, subject)

    def refs(people: Iterable[User]) -> list[PersonRef]:
        return [person(one) for one in people if one.pk != user.pk]

    return ReviewCandidates(approvers=refs(found.approvers), others=refs(found.others))


@router.get("/review-candidates/{kind}", response=ReviewCandidates)
def list_candidates(request: Request, kind: str) -> ReviewCandidates:
    """Who can be asked to look at a new record of this kind."""
    return _candidates(request.user, workflow_named(kind))


@router.get("/reviews/{kind}/{uuid:subject_id}/candidates", response=ReviewCandidates)
def list_candidates_for(request: Request, kind: str, subject_id: UUID) -> ReviewCandidates:
    """The same for a record, without its authors and those who were asked already."""
    subject = _find(request.user, kind, subject_id)
    return _candidates(request.user, workflow_named(kind), subject)


class NewReviewer(BaseModel):
    person: UUID


@router.post("/reviews/{kind}/{uuid:subject_id}/reviewers", response=ReviewPanel)
def ask_person(request: Request, kind: str, subject_id: UUID, data: NewReviewer) -> ReviewPanel:
    subject = _find(request.user, kind, subject_id)
    steps.ask(request.user, subject, get(User, pk=data.person))
    return panel(request.user, _find(request.user, kind, subject_id))


@router.delete("/reviews/{kind}/{uuid:subject_id}/reviewers/{uuid:person_id}", response={204: None})
def unask_person(request: Request, kind: str, subject_id: UUID, person_id: UUID) -> HttpResponse:
    steps.unask(request.user, _find(request.user, kind, subject_id), get(User, pk=person_id))
    return HttpResponse(status=204)


# --- For the forms of other files ------------------------------------------


class SendForApproval(BaseModel):
    """Send what was just saved, in the same step."""

    to: UUID | None = None
    text: str = ""


def send_if_wanted[T: Reviewable](user: User, subject: T, wanted: SendForApproval | None) -> T:
    """Call it in the transaction that saved the record."""
    if wanted is None:
        return subject
    to = _someone(wanted.to)
    return steps.submit(user, subject, subject.version, to=to, text=wanted.text)
