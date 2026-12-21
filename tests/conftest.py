import pytest

from accounts.models import Role, RolePrivilege, User, UserRole


@pytest.fixture
def make_user(db):
    def make(username, *privileges, **fields):
        user = User.objects.create_user(username, **fields)
        if privileges:
            role = Role.objects.create(name=f"role of {username}")
            for privilege in privileges:
                RolePrivilege.objects.create(role=role, privilege=privilege)
            UserRole.objects.create(user=user, role=role, source=UserRole.Source.MANUAL)
        return user

    return make


@pytest.fixture
def manager(make_user):
    return make_user("manager", "user.manage")
