"""Who may do what. Every rule of every module asks here."""

from django.db.models import Q, QuerySet

from partstudio.core.errors import Denied
from partstudio.platform.identity.models import RolePrivilege, User
from partstudio.platform.identity.privileges import Privilege


def require(actor: User, privilege: Privilege) -> None:
    if not actor.may(privilege):
        raise Denied(f"You need the privilege “{privilege.label}” for this.")


def holders(privilege: Privilege) -> Q:
    """Selects the people with this privilege."""
    granted = RolePrivilege.objects.filter(privilege=privilege)
    return Q(is_superuser=True) | Q(assignments__role__in=granted.values("role"))


def people_with(privilege: Privilege) -> QuerySet[User]:
    return User.objects.filter(holders(privilege), is_active=True).distinct()
