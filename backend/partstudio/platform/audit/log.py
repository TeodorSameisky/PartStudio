"""Write to the audit log and read what it says about an item."""

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from django.db.models import Q

from partstudio.core.context import ai_client
from partstudio.platform.audit.models import AuditEvent

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

type State = Mapping[str, Any]


class Audited(Protocol):
    """Anything the log can speak about. The type name is stored, so it must never change."""

    AUDIT_TYPE: ClassVar[str]

    @property
    def pk(self) -> Any: ...


def record(
    actor: "AbstractBaseUser | None",
    action: str,
    entity: Audited,
    *,
    before: State | None = None,
    after: State | None = None,
    snapshot: State | None = None,
    reason: str = "",
) -> AuditEvent:
    """Write an event, inside the transaction that makes the change. No actor: the system."""
    return AuditEvent.objects.create(
        actor_id=actor.pk if actor else None,
        actor_label=str(actor)[:200] if actor else "System",
        via=ai_client.get(),
        action=action,
        entity_type=entity.AUDIT_TYPE,
        entity_id=str(entity.pk),
        entity_label=str(entity)[:300],
        before=before,
        after=after,
        snapshot=snapshot,
        reason=reason,
    )


def differing(before: State, after: State) -> tuple[dict[str, Any], dict[str, Any]]:
    """Only the fields that are not the same, from both states."""
    names = [name for name in {**before, **after} if before.get(name) != after.get(name)]
    return {name: before.get(name) for name in names}, {name: after.get(name) for name in names}


def record_change(
    actor: "AbstractBaseUser | None",
    action: str,
    entity: Audited,
    before: State,
    after: State,
    *,
    reason: str = "",
) -> bool:
    """Write an event if something differs. Only the fields that differ are stored."""
    old, new = differing(before, after)
    if old == new:
        return False
    record(actor, action, entity, before=old, after=new, reason=reason)
    return True


def about(items: Iterable[Audited]) -> Q:
    """Selects the events about these items."""
    by_type: dict[str, list[str]] = {}
    for item in items:
        by_type.setdefault(item.AUDIT_TYPE, []).append(str(item.pk))
    wanted = Q(pk__in=[])
    for kind, ids in by_type.items():
        wanted |= Q(entity_type=kind, entity_id__in=ids)
    return wanted
