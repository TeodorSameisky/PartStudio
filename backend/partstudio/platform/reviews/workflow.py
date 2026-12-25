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
from django.db.models import Exists, OuterRef, QuerySet

from partstudio.core.errors import Conflict, Missing, Outdated
from partstudio.core.models import lock
from partstudio.platform.audit.vocabulary import describe
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege
from partstudio.platform.reviews.models import AboutSubject, Contributor, Reviewable, State, Step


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

    def decidable_by(self, actor: User, records: QuerySet[T]) -> QuerySet[T]:
        """The records without an `obstacle` for this person."""
        return records

    def belongs_to(self, subject: T) -> Reviewable | None:
        """Another record whose decision includes this one, so it is not decided on its own."""
        return None

    def on_their_own(self, records: QuerySet[T]) -> QuerySet[T]:
        """The records that do not belong to another one."""
        return records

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
    Contributor.objects.get_or_create(**reference(subject), user=actor)


def is_own_work(actor: User, subject: Reviewable) -> bool:
    """Whether this person may not decide because they worked on it."""
    if settings.ALLOW_SELF_APPROVAL:
        return False
    return Contributor.objects.filter(**reference(subject), user=actor).exists()


def without_own_work[T: Reviewable](
    actor: User, workflow: Workflow[T], records: QuerySet[T]
) -> QuerySet[T]:
    if settings.ALLOW_SELF_APPROVAL:
        return records
    return records.exclude(Exists(rows_about(Contributor, workflow.kind).filter(user=actor)))
