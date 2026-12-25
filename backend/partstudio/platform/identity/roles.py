"""Rules for roles, for people's roles and for the groups of the sign-in provider."""

from collections.abc import Iterable
from typing import Any

from django.db import transaction

from partstudio.core.errors import Conflict, Denied
from partstudio.core.models import lock
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import (
    GroupMapping,
    Role,
    RoleAssignment,
    RolePrivilege,
    RoleSource,
    User,
)
from partstudio.platform.identity.privileges import Privilege


def _role_state(role: Role) -> dict[str, Any]:
    codes = role.granted.values_list("privilege", flat=True)
    return {
        "name": role.name,
        "description": role.description,
        "privileges": sorted(Privilege(code).label for code in codes if code in Privilege.values),
    }


@transaction.atomic
def save_role(
    actor: User,
    role: Role | None = None,
    *,
    name: str,
    description: str,
    privileges: Iterable[Privilege],
) -> Role:
    require(actor, Privilege.USER_MANAGE)
    wanted = {privilege.value for privilege in privileges}
    before = None
    if role is None:
        role = Role()
    else:
        role = lock(role)
        before = _role_state(role)
    role.name, role.description = name.strip(), description.strip()
    role.save_checked()
    role.granted.exclude(privilege__in=wanted).delete()
    RolePrivilege.objects.bulk_create(
        [RolePrivilege(role=role, privilege=code) for code in sorted(wanted)],
        ignore_conflicts=True,
    )
    if before is None:
        record(actor, "role.created", role, after=_role_state(role))
    else:
        record_change(actor, "role.changed", role, before, _role_state(role))
    return role


@transaction.atomic
def delete_role(actor: User, role: Role) -> None:
    require(actor, Privilege.USER_MANAGE)
    role = lock(role)
    if role.assignments.exists() or role.mappings.exists():
        raise Conflict("This role is still assigned to users or groups.")
    record(actor, "role.deleted", role, before=_role_state(role))
    role.delete()


def _user_state(user: User) -> dict[str, Any]:
    names = user.assignments.order_by("role__name").values_list("role__name", "source")
    return {
        "may_sign_in": user.is_active,
        "roles": [f"{name} (group)" if by == RoleSource.GROUP else name for name, by in names],
    }


@transaction.atomic
def update_user(actor: User, user: User, *, roles: Iterable[Role], active: bool) -> User:
    """Set the manually assigned roles and whether the person may sign in."""
    require(actor, Privilege.USER_MANAGE)
    user = lock(user)
    if user.is_superuser and not actor.is_superuser:
        raise Denied("Only the emergency administrator can change this account.")
    if user.pk == actor.pk and not active:
        raise Conflict("You cannot disable your own account.")
    before = _user_state(user)
    user.is_active = active
    user.save(update_fields=["is_active"])
    _set_roles(user, roles, RoleSource.MANUAL)
    record_change(actor, "user.changed", user, before, _user_state(user))
    return user


@transaction.atomic
def sync_group_roles(user: User, groups: Iterable[str]) -> None:
    """Replace the group-based roles with those the provider reports at sign-in."""
    user = lock(user)
    before = _user_state(user)
    roles = Role.objects.filter(mappings__group__in=list(groups)).distinct()
    _set_roles(user, roles, RoleSource.GROUP)
    record_change(None, "user.groups_synced", user, before, _user_state(user))


def _set_roles(user: User, roles: Iterable[Role], source: RoleSource) -> None:
    roles = list(roles)
    user.assignments.filter(source=source).exclude(role__in=roles).delete()
    RoleAssignment.objects.bulk_create(
        [RoleAssignment(user=user, role=role, source=source) for role in roles],
        ignore_conflicts=True,
    )


@transaction.atomic
def add_group_mapping(actor: User, *, group: str, role: Role) -> GroupMapping:
    """It applies when the members sign in the next time."""
    require(actor, Privilege.USER_MANAGE)
    mapping = GroupMapping(group=group.strip(), role=role).save_checked()
    record(actor, "group_mapping.created", mapping, after={"group": group, "role": role.name})
    return mapping


@transaction.atomic
def delete_group_mapping(actor: User, mapping: GroupMapping) -> None:
    """Members keep the role until they next sign in."""
    require(actor, Privilege.USER_MANAGE)
    state = {"group": mapping.group, "role": mapping.role.name}
    record(actor, "group_mapping.deleted", mapping, before=state)
    mapping.delete()
