"""What is special about one kind of record that is approved.

A module describes its kind in a subclass of `Workflow` and registers it when Django starts:

    class PartWorkflow(Workflow[PartRevision]):
        model = PartRevision
        view, edit = Privilege.PART_VIEW, Privilege.PART_DRAFT
        send, decide = Privilege.PART_SUBMIT, Privilege.PART_APPROVE

        def check_ready(self, subject): ...

    register(PartWorkflow())

The steps, the inbox and the API then work for it without further code. What the pages need is
listed in docs/architecture/approval.md.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from django.conf import settings
from django.db.models import Exists, OuterRef, Q, QuerySet

from partstudio.core.context import ai_client
from partstudio.core.errors import Conflict, Missing, Outdated
from partstudio.core.models import lock
from partstudio.platform.audit.vocabulary import describe
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import (
    OPEN,
    AboutSubject,
    Contributor,
    Reviewable,
    State,
    Step,
)

NONE = Q(pk__in=[])  # selects no record
# Open records of one kind that a person has through AI clients. Nobody checks more than that, and
# a client that goes astray must not use up part numbers, which exist for ever.
MOST_THROUGH_CLIENTS = 100


@dataclass(frozen=True)
class Evidence:
    """What the audit log keeps of an approval."""

    before: Mapping[str, Any] | None = None
    after: Mapping[str, Any] | None = None
    snapshot: Mapping[str, Any] | None = None


class Workflow[T: Reviewable]:
    model: type[T]

    # The privileges to see it, to change it, to send it for approval and to decide.
    view: ClassVar[Privilege]
    edit: ClassVar[Privilege]
    send: ClassVar[Privilege]
    decide: ClassVar[Privilege]

    # Where a record goes when its author takes it back or the reviewer does not agree.
    taken_back_to: ClassVar[State] = State.DRAFT
    returned_to: ClassVar[State] = State.DRAFT
    can_discard: ClassVar[bool] = True
    can_restore: ClassVar[bool] = False
    can_revoke: ClassVar[bool] = False  # end an approval, because nothing builds on it

    # Another kind that can take records of this one along, see `following`.
    goes_with: ClassVar[str] = ""

    # For the audit log: its area, and the words for the steps if they differ from the usual ones.
    area: ClassVar[tuple[str, str]]
    words: ClassVar[Mapping[Step, str]] = {}

    @property
    def kind(self) -> str:
        return self.model.AUDIT_TYPE

    # --- To be changed by the modules where they need it

    def shown(self) -> QuerySet[T]:
        """All records, with what is needed to show their names."""
        return self.model._default_manager.all()

    def about(self, subject: T) -> str:
        """A line that helps to recognise the record."""
        return ""

    def lock(self, subject: T) -> T:
        """Lock the record, after whatever has to be locked before it."""
        return lock(subject)

    def check_ready(self, subject: T) -> None:
        """Raise an error if the record is not complete enough to be sent."""

    def check_discard(self, subject: T) -> None:
        """Raise an error if the record is still needed."""

    def obstacle(self, actor: User, subject: T) -> str:
        """Why this person may not approve it, besides a missing privilege and own work."""
        return ""

    def blocked(self, actor: User) -> Q:
        """Selects the records with an `obstacle` for this person."""
        return NONE

    def belongs_to(self, subject: T) -> Reviewable | None:
        """Another record whose decision includes this one, so it is not decided on its own."""
        return None

    def on_their_own(self, records: QuerySet[T]) -> QuerySet[T]:
        """The records that do not belong to another one."""
        return records

    def following(self, leader: Any) -> QuerySet[T]:
        """The open records that go along with a record of the kind `goes_with`.

        They are sent, returned and decided together with it and have no steps of their own.
        The leader is given by its ID, or by an `OuterRef` in a query about many leaders.
        """
        return self.model._default_manager.none()

    def along(self, subject: T) -> Iterable[Reviewable]:
        """What is decided together with it besides the records of `following`."""
        return ()

    def submitted(self, actor: User, subject: T, to: User | None) -> None:
        """Do what follows when the record was sent, in the same transaction."""

    def approved(self, actor: User, subject: T) -> Evidence:
        """Do what follows from the approval, in the same transaction."""
        return Evidence()

    def ended(self, actor: User, subject: T, text: str) -> None:
        """Do what follows when the record was discarded, in the same transaction."""

    # --- The same for every kind

    def acquire(self, subject: T, version: int | None, *states: State) -> T:
        """The locked record in one of these states, with a new version. The caller saves it."""
        current = self.lock(subject)
        if current.state not in states or version not in (None, current.version):
            raise Outdated()
        current.version += 1
        return current

    def acquire_draft(self, actor: User, subject: T, version: int | None = None) -> T:
        """For every change of the content. Who makes one may not approve the record."""
        current = self.lock(subject)
        if current.state == State.IN_REVIEW:
            raise Conflict("This is waiting for approval. Take it back to change it.")
        if current.state != State.DRAFT:
            raise Conflict("This is already decided and cannot be changed.")
        if version not in (None, current.version):
            raise Outdated()
        current.version += 1
        contribute(actor, current)
        return current


# --- Registry --------------------------------------------------------------

_workflows: dict[str, Workflow[Any]] = {}


def register(workflow: Workflow[Any]) -> None:
    _workflows[workflow.kind] = workflow
    code, name = workflow.area
    words = {step: workflow.words.get(step, step.label) for step in Step}
    describe(
        code,
        name,
        types={workflow.kind},
        actions={
            **{f"{workflow.kind}.{step.value}": word for step, word in words.items()},
            f"{workflow.kind}.reviewed": "Reviewed",  # only in data of the first version
        },
    )


def workflows() -> Iterable[Workflow[Any]]:
    return _workflows.values()


def workflow_named(kind: str) -> Workflow[Any]:
    if kind not in _workflows:
        raise Missing("Nothing of this kind is reviewed.")
    return _workflows[kind]


def workflow_of[T: Reviewable](subject: T) -> Workflow[T]:
    return _workflows[subject.AUDIT_TYPE]


# --- Contributors ----------------------------------------------------------


def reference(subject: Reviewable) -> dict[str, Any]:
    """How conversation, requests and contributors refer to the record."""
    return {"subject_type": subject.AUDIT_TYPE, "subject_id": subject.pk}


def rows_about[R: AboutSubject](model: type[R], kind: str) -> QuerySet[R]:
    """Rows for the record of the outer query."""
    return model._default_manager.filter(subject_type=kind, subject_id=OuterRef("pk"))


def contribute(actor: User, subject: Reviewable) -> None:
    client = ai_client.get()
    _, is_new = Contributor.objects.get_or_create(**reference(subject), user=actor, via=client)
    if client and is_new:
        _limit_clients(actor, subject)


def _limit_clients(actor: User, subject: Reviewable) -> None:
    helped = rows_about(Contributor, subject.AUDIT_TYPE).filter(user=actor).exclude(via="")
    records = type(subject)._default_manager.filter(Exists(helped), state__in=OPEN)
    if records.count() > MOST_THROUGH_CLIENTS:
        raise Conflict(
            f"There are already {MOST_THROUGH_CLIENTS} open drafts of this kind that AI clients "
            "prepared. Check them and send them for approval first."
        )


def is_own_work(actor: User, subject: Reviewable) -> bool:
    """Whether this person may not decide because they worked on it."""
    if settings.ALLOW_SELF_APPROVAL:
        return False
    return Contributor.objects.filter(**reference(subject), user=actor).exists()


def own_work(actor: User, workflow: Workflow[Any]) -> Q:
    """Selects the records of this kind that this person may not decide for that reason."""
    if settings.ALLOW_SELF_APPROVAL:
        return NONE
    return Q(Exists(rows_about(Contributor, workflow.kind).filter(user=actor)))


# --- Records that go along with another one ---------------------------------


def followers(leader: Reviewable) -> list[Reviewable]:
    """Records of other kinds that take every step together with this one."""
    return [
        follower
        for flow in workflows()
        if flow.goes_with == leader.AUDIT_TYPE
        for follower in flow.following(leader.pk)
    ]


def clients_of(subject: Reviewable) -> list[str]:
    """The AI clients that wrote in a record, or in what is decided together with it."""
    together = [subject, *followers(subject), *workflow_of(subject).along(subject)]
    wanted = NONE
    for one in together:
        wanted |= Q(**reference(one))
    helped = Contributor.objects.filter(wanted).exclude(via="").order_by()
    return sorted(set(helped.values_list("via", flat=True)))


def blocked_by_followers(actor: User, workflow: Workflow[Any]) -> Q:
    """Selects the records that take something along which this person may not approve."""
    found = NONE
    for other in workflows():
        if other.goes_with == workflow.kind:
            along = other.following(OuterRef("pk"))
            if actor.may(other.decide):
                along = along.filter(own_work(actor, other) | other.blocked(actor))
            found |= Q(Exists(along))
    return found
