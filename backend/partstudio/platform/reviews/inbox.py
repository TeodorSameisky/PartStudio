"""What waits for a person, and what they can do about one record."""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from django.db.models import Count, Exists, OuterRef, Q, QuerySet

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
from partstudio.platform.reviews.steps import may_ask, why_not_approve
from partstudio.platform.reviews.workflow import (
    Workflow,
    blocked_by_followers,
    is_own_work,
    own_work,
    reference,
    rows_about,
    workflow_of,
    workflows,
)

MOST = 100  # per kind and list; the pages say how many there are

# The newest of these says how an open record got its state.
MOVES = (Step.SUBMITTED, Step.TAKEN_BACK, Step.RETURNED, Step.RESTORED)


@dataclass
class Item:
    workflow: Workflow[Any]
    subject: Reviewable
    asked: bool = False  # this person was asked by name
    move: Entry | None = None

    @property
    def returned(self) -> bool:
        """A reviewer wants something changed."""
        return self.move is not None and self.move.step == Step.RETURNED


@dataclass
class Inbox:
    waiting: list[Item] = field(default_factory=list)  # this person should decide or comment
    others: list[Item] = field(default_factory=list)  # they could decide, someone else was asked
    own: list[Item] = field(default_factory=list)  # their open work


def _due_requests(kind: str) -> QuerySet[ReviewRequest]:
    """Requests for the record of the outer query that nobody answered in this version."""
    due = Q(answered_version=None) | Q(answered_version__lt=OuterRef("version"))
    return rows_about(ReviewRequest, kind).filter(due)


def _asked_of(user: User, flow: Workflow[Any]) -> QuerySet[Any]:
    if not user.may(flow.view):
        return flow.shown().none()
    waiting = flow.on_their_own(flow.shown().filter(state=State.IN_REVIEW))
    return waiting.filter(Exists(_due_requests(flow.kind).filter(user=user)))


def _decidable(user: User, flow: Workflow[Any]) -> QuerySet[Any]:
    """What waits, this person may approve and nobody asked them for by name."""
    records = flow.shown().annotate(someone_asked=Exists(_due_requests(flow.kind)))
    if not (user.may(flow.view) and user.may(flow.decide)):
        return records.none()
    waiting = flow.on_their_own(records.filter(state=State.IN_REVIEW))
    for reason in (own_work, blocked_by_followers):
        waiting = waiting.exclude(reason(user, flow))
    asked = Exists(_due_requests(flow.kind).filter(user=user))
    return waiting.exclude(flow.blocked(user)).exclude(asked)


def _own(user: User, flow: Workflow[Any]) -> QuerySet[Any]:
    mine = rows_about(Contributor, flow.kind).filter(user=user)
    return flow.on_their_own(flow.shown().filter(Exists(mine), state__in=OPEN))


def inbox(user: User, kinds: Collection[str] = ()) -> Inbox:
    """Of all kinds of records, or only of some."""
    flows = [flow for flow in workflows() if not kinds or flow.kind in kinds]
    found = Inbox()
    for flow in flows:
        asked = _asked_of(user, flow).order_by("submitted_at")[:MOST]
        found.waiting += [Item(flow, subject, asked=True) for subject in asked]
    for flow in flows:
        for subject in _decidable(user, flow).order_by("submitted_at")[:MOST]:
            target = found.others if subject.someone_asked else found.waiting
            target.append(Item(flow, subject))
        if user.may(flow.view):
            own = _own(user, flow).order_by("-created_at")[:MOST]
            found.own += [Item(flow, subject) for subject in own]
    _add_moves([*found.waiting, *found.others, *found.own])
    return found


def count_waiting(user: User) -> int:
    """For the number beside “Reviews” in the navigation."""
    return sum(
        _asked_of(user, flow).count() + _decidable(user, flow).filter(someone_asked=False).count()
        for flow in workflows()
    )


def _add_moves(items: Sequence[Item]) -> None:
    ids = {item.subject.pk for item in items}
    entries = Entry.objects.filter(subject_id__in=ids, step__in=MOVES)
    newest = {
        entry.subject_id: entry
        for entry in entries.select_related("author", "author__picture").order_by("at")
    }
    for item in items:
        item.move = newest.get(item.subject.pk)


# --- One record ------------------------------------------------------------


@dataclass(frozen=True)
class Options:
    """What this person can do with the record now."""

    send: bool = False
    take_back: bool = False
    approve: bool = False
    send_back: bool = False
    discard: bool = False
    restore: bool = False
    revoke: bool = False
    comment: bool = False
    ask: bool = False
    obstacle: str = ""  # why somebody who approves such records may not approve this one
    # Its decision includes this record, so the review page of that one is the right place.
    decided_with: Reviewable | None = None


def options(user: User, subject: Reviewable) -> Options:
    flow = workflow_of(subject)
    draft, waiting = subject.state == State.DRAFT, subject.state == State.IN_REVIEW
    if other := flow.belongs_to(subject):
        follows, may_edit = bool(flow.goes_with), user.may(flow.edit)
        return Options(
            take_back=waiting and may_edit and not follows,
            discard=draft and may_edit and follows,
            decided_with=other,
        )
    reason = why_not_approve(user, subject) if waiting else ""
    return Options(
        send=draft and user.may(flow.send),
        take_back=waiting and user.may(flow.edit),
        approve=waiting and not reason,
        send_back=waiting and user.may(flow.decide) and not is_own_work(user, subject),
        discard=subject.is_open and flow.can_discard and user.may(flow.edit),
        restore=subject.state == State.DISCARDED and flow.can_restore and user.may(flow.edit),
        revoke=subject.is_approved and flow.can_revoke and user.may(flow.decide),
        comment=subject.is_open and user.may(flow.view),
        ask=waiting and may_ask(user, flow),
        obstacle=reason if user.may(flow.decide) else "",
    )


def _entries(subject: Reviewable) -> QuerySet[Entry]:
    return Entry.objects.filter(**reference(subject)).select_related("author", "person")


def conversation(subject: Reviewable) -> QuerySet[Entry]:
    """Comments and steps in the order they happened, with their images."""
    return _entries(subject).prefetch_related("images")


def requests_for(subject: Reviewable) -> QuerySet[ReviewRequest]:
    return ReviewRequest.objects.filter(**reference(subject)).select_related("user")


def pending(subject: Reviewable) -> list[User]:
    """People who were asked and have not answered this version."""
    if subject.state != State.IN_REVIEW:
        return []
    return [
        request.user
        for request in requests_for(subject)
        if (request.answered_version or 0) < subject.version
    ]


def last_move(subject: Reviewable) -> Entry | None:
    """How an open record got its state, for example that it was returned and why."""
    return _entries(subject).filter(step__in=MOVES).order_by("-at").first()


def comment_counts(kind: str, ids: Iterable[UUID]) -> dict[UUID, int]:
    """How many entries with words or images the conversations of these records have."""
    images = EntryImage.objects.filter(entry=OuterRef("pk"))
    entries = Entry.objects.filter(~Q(text="") | Exists(images), subject_type=kind)
    found = entries.filter(subject_id__in=list(ids)).order_by()
    counted = found.values("subject_id").annotate(number=Count("pk"))
    return dict(counted.values_list("subject_id", "number"))
