"""Rules for users and roles. Pages, API and MCP must all go through here."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from accounts.models import GroupMapping, Role, RolePrivilege, User, UserRole
from accounts.privileges import Privilege
from audit.models import record


def require(actor, privilege):
    if Privilege(privilege).value not in actor.privileges:
        raise PermissionDenied(f"Missing privilege: {privilege}")


def _role_state(role):
    return {
        "name": role.name,
        "description": role.description,
        "privileges": sorted(role.granted.values_list("privilege", flat=True)),
    }


@transaction.atomic
def save_role(actor, *, name, description, privileges, role=None):
    require(actor, Privilege.USER_MANAGE)
    wanted = {Privilege(p).value for p in privileges}
    if role is None:
        role, before = Role(), None
    else:
        role = Role.objects.select_for_update().get(pk=role.pk)
        before = _role_state(role)
    role.name, role.description = name, description
    role.full_clean()
    role.save()
    role.granted.exclude(privilege__in=wanted).delete()
    RolePrivilege.objects.bulk_create(
        [RolePrivilege(role=role, privilege=p) for p in sorted(wanted)], ignore_conflicts=True
    )
    after = _role_state(role)
    if before != after:
        record(
            actor, "role.changed" if before else "role.created", role, before=before, after=after
        )
    return role


@transaction.atomic
def delete_role(actor, role):
    require(actor, Privilege.USER_MANAGE)
    role = Role.objects.select_for_update().get(pk=role.pk)
    if role.assignments.exists() or role.mappings.exists():
        raise ValidationError("This role is still assigned to users or groups.")
    record(actor, "role.deleted", role, before=_role_state(role))
    role.delete()


def _user_state(user):
    names = user.assignments.order_by("role__name").values_list("role__name", "source")
    return {"active": user.is_active, "roles": [f"{name} ({source})" for name, source in names]}


@transaction.atomic
def update_user(actor, user, *, roles, active):
    """Set the manually assigned roles and whether the account may sign in."""
    require(actor, Privilege.USER_MANAGE)
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.is_superuser and not actor.is_superuser:
        raise PermissionDenied("Only the emergency administrator can change this account.")
    if user.pk == actor.pk and not active:
        raise ValidationError("You cannot disable your own account.")
    before = _user_state(user)
    user.is_active = active
    user.save(update_fields=["is_active"])
    _set_roles(user, roles, UserRole.Source.MANUAL)
    after = _user_state(user)
    if before != after:
        record(actor, "user.changed", user, before=before, after=after)
    return user


@transaction.atomic
def sync_group_roles(user, groups):
    """Replace the group-based roles with those the provider reports at sign-in."""
    user = User.objects.select_for_update().get(pk=user.pk)
    before = _user_state(user)
    roles = Role.objects.filter(mappings__group__in=groups).distinct()
    _set_roles(user, roles, UserRole.Source.GROUP)
    after = _user_state(user)
    if before != after:
        record(None, "user.groups_synced", user, before=before, after=after)


def _set_roles(user, roles, source):
    roles = list(roles)
    user.assignments.filter(source=source).exclude(role__in=roles).delete()
    UserRole.objects.bulk_create(
        [UserRole(user=user, role=role, source=source) for role in roles], ignore_conflicts=True
    )


@transaction.atomic
def add_group_mapping(actor, *, group, role):
    require(actor, Privilege.USER_MANAGE)
    mapping = GroupMapping(group=group, role=role)
    mapping.full_clean()
    mapping.save()
    record(actor, "group_mapping.created", mapping, after={"group": group, "role": role.name})
    return mapping


@transaction.atomic
def delete_group_mapping(actor, mapping):
    """Members keep the role until they next sign in."""
    require(actor, Privilege.USER_MANAGE)
    state = {"group": mapping.group, "role": mapping.role.name}
    record(actor, "group_mapping.deleted", mapping, before=state)
    mapping.delete()
