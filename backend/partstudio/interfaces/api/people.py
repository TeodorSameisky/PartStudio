"""People, their roles, and the groups of the sign-in provider."""

from datetime import datetime
from uuid import UUID

from django.db.models import Count, Q, QuerySet
from django.http import HttpResponse
from ninja import Query, Router
from pydantic import BaseModel, Field

from partstudio.core.errors import Conflict
from partstudio.core.models import get
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PersonRef, person
from partstudio.interfaces.api.files import send_picture
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity import pictures, roles
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import GroupMapping, Role, RoleSource, User
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["People"])


# --- People ----------------------------------------------------------------


class RoleOfPerson(BaseModel):
    id: UUID
    name: str
    source: RoleSource


class PersonDetail(BaseModel):
    person: PersonRef
    username: str
    email: str
    active: bool  # may sign in
    emergency: bool
    last_sign_in: datetime | None
    roles: list[RoleOfPerson]


def _people() -> QuerySet[User]:
    return User.objects.prefetch_related("assignments__role").order_by(
        "first_name", "last_name", "username"
    )


def _detail(user: User) -> PersonDetail:
    assigned = sorted(user.assignments.all(), key=lambda one: (one.role.name, one.source))
    return PersonDetail(
        person=person(user),
        username=user.username,
        email=user.email,
        active=user.is_active,
        emergency=user.is_superuser,
        last_sign_in=user.last_login,
        roles=[
            RoleOfPerson(id=one.role.pk, name=one.role.name, source=RoleSource(one.source))
            for one in assigned
        ],
    )


class PeopleQuery(PageQuery):
    q: str = ""


@router.get("/people", response=Page[PersonDetail])
def list_people(request: Request, query: Query[PeopleQuery]) -> Page[PersonDetail]:
    require(request.user, Privilege.USER_MANAGE)
    people = _people()
    for word in query.q.split():
        people = people.filter(
            Q(first_name__icontains=word)
            | Q(last_name__icontains=word)
            | Q(username__icontains=word)
            | Q(email__icontains=word)
        )
    return page_of_rows(people, query, lambda rows: [_detail(user) for user in rows])


@router.get("/people/{uuid:person_id}", response=PersonDetail)
def get_person(request: Request, person_id: UUID) -> PersonDetail:
    require(request.user, Privilege.USER_MANAGE)
    return _detail(get(_people(), pk=person_id))


class PersonChange(BaseModel):
    roles: list[UUID]  # those assigned here; roles from groups stay as they are
    active: bool


@router.put("/people/{uuid:person_id}", response=PersonDetail)
def update_person(request: Request, person_id: UUID, data: PersonChange) -> PersonDetail:
    user = get(User, pk=person_id)
    wanted = Role.objects.filter(pk__in=data.roles)
    roles.update_user(request.user, user, roles=wanted, active=data.active)
    return _detail(get(_people(), pk=person_id))


@router.get("/people/{uuid:person_id}/picture", response={200: None})
def get_person_picture(request: Request, person_id: UUID, small: bool = False) -> HttpResponse:
    """Everyone may see it. Add its ID as `v`, so that a new picture has another address."""
    user = get(User.objects.select_related("picture"), pk=person_id)
    return send_picture(user.picture, small=small)


@router.delete("/people/{uuid:person_id}/picture", response={204: None})
def remove_person_picture(request: Request, person_id: UUID) -> HttpResponse:
    pictures.remove_picture(request.user, get(User, pk=person_id))
    return HttpResponse(status=204)


# --- Roles -----------------------------------------------------------------


class RoleDetail(BaseModel):
    id: UUID
    name: str
    description: str
    privileges: list[Privilege]
    people: int
    groups: int


class RoleData(BaseModel):
    name: str
    description: str = ""
    privileges: list[Privilege] = Field(default_factory=list)


def _role_details(found: QuerySet[Role]) -> list[RoleDetail]:
    counted = found.annotate(
        people=Count("assignments__user", distinct=True), groups=Count("mappings", distinct=True)
    )
    rows = counted.order_by("name").prefetch_related("granted")
    details = []
    for role in rows:
        granted = {one.privilege for one in role.granted.all()}
        details.append(
            RoleDetail(
                id=role.pk,
                name=role.name,
                description=role.description,
                privileges=[privilege for privilege in Privilege if privilege in granted],
                people=role.people,
                groups=role.groups,
            )
        )
    return details


def _role(pk: UUID) -> RoleDetail:
    return _role_details(Role.objects.filter(pk=get(Role, pk=pk).pk))[0]


@router.get("/roles", response=list[RoleDetail])
def list_roles(request: Request) -> list[RoleDetail]:
    require(request.user, Privilege.USER_MANAGE)
    return _role_details(Role.objects.all())


@router.post("/roles", response={201: RoleDetail})
def create_role(request: Request, data: RoleData) -> RoleDetail:
    return _role(roles.save_role(request.user, **dict(data)).pk)


@router.get("/roles/{uuid:role_id}", response=RoleDetail)
def get_role(request: Request, role_id: UUID) -> RoleDetail:
    require(request.user, Privilege.USER_MANAGE)
    return _role(role_id)


@router.put("/roles/{uuid:role_id}", response=RoleDetail)
def update_role(request: Request, role_id: UUID, data: RoleData) -> RoleDetail:
    return _role(roles.save_role(request.user, get(Role, pk=role_id), **dict(data)).pk)


@router.delete("/roles/{uuid:role_id}", response={204: None})
def delete_role(request: Request, role_id: UUID) -> HttpResponse:
    roles.delete_role(request.user, get(Role, pk=role_id))
    return HttpResponse(status=204)


# --- Groups of the sign-in provider ----------------------------------------


class GroupRole(BaseModel):
    id: UUID
    group: str
    role_id: UUID
    role: str


class NewGroupRole(BaseModel):
    group: str
    role_id: UUID


def _group_role(mapping: GroupMapping) -> GroupRole:
    return GroupRole(
        id=mapping.pk, group=mapping.group, role_id=mapping.role.pk, role=mapping.role.name
    )


@router.get("/group-roles", response=list[GroupRole])
def list_group_roles(request: Request) -> list[GroupRole]:
    """Which roles the members of a group get when they sign in."""
    require(request.user, Privilege.USER_MANAGE)
    return [_group_role(mapping) for mapping in GroupMapping.objects.select_related("role")]


@router.post("/group-roles", response={201: GroupRole})
def create_group_role(request: Request, data: NewGroupRole) -> GroupRole:
    require(request.user, Privilege.USER_MANAGE)
    role = get(Role, pk=data.role_id)
    if GroupMapping.objects.filter(group=data.group.strip(), role=role).exists():
        raise Conflict("This group already has this role.")
    return _group_role(roles.add_group_mapping(request.user, group=data.group, role=role))


@router.delete("/group-roles/{uuid:group_role_id}", response={204: None})
def delete_group_role(request: Request, group_role_id: UUID) -> HttpResponse:
    roles.delete_group_mapping(request.user, get(GroupMapping, pk=group_role_id))
    return HttpResponse(status=204)
