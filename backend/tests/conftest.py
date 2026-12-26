"""People and data that many tests need. `tests.world` has the functions to make more."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from django.db import connection

from partstudio.domain.parts.categories import create_category
from partstudio.domain.parts.models import Category, Part
from partstudio.platform.identity.models import Role, RoleAssignment, RolePrivilege, User
from tests import world


@pytest.fixture(autouse=True)
def storage(settings: Any, tmp_path: Path) -> None:
    """Every test has its own empty file storage."""
    folder = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": tmp_path / "blobs", "allow_overwrite": True},
    }
    settings.STORAGES = {**settings.STORAGES, "blobs": folder}


@pytest.fixture
def _seeds_again(django_db_setup: None, django_db_blocker: Any) -> Iterator[None]:
    yield
    with django_db_blocker.unblock():
        seeds = connection._test_serialized_contents  # type: ignore[attr-defined]
        connection.creation.deserialize_db_from_string(seeds)


@pytest.fixture
def committed_db(
    _seeds_again: None, django_db_serialized_rollback: None, transactional_db: None
) -> None:
    """For tests with several connections. All other tests are one transaction, rolled back.

    The database is emptied afterwards, so what the migrations created is put back.
    """


@pytest.fixture
def make_user(db: None) -> Callable[..., User]:
    def make(username: str, *privileges: str, **fields: Any) -> User:
        user = User.objects.create_user(username, **fields)
        if privileges:
            role = Role.objects.create(name=f"role of {username}")
            RolePrivilege.objects.bulk_create(
                [RolePrivilege(role=role, privilege=code) for code in privileges]
            )
            RoleAssignment.objects.create(user=user, role=role, source="manual")
        return user

    return make


@pytest.fixture
def ada(make_user: Callable[..., User]) -> User:
    """An engineer: prepares everything, approves nothing."""
    return make_user(
        "ada",
        *("part.view", "part.draft", "part.submit", "source.draft", "cad.edit", "cad.download"),
        *("product.view", "product.edit", "product.download", "cost.view", "cost.edit"),
    )


@pytest.fixture
def ben(make_user: Callable[..., User]) -> User:
    """Approves everything, prepares nothing."""
    return make_user(
        "ben",
        *("part.view", "part.approve", "source.approve", "cad.approve", "cad.download"),
        *("product.view", "product.download", "product.release", "cost.view"),
    )


@pytest.fixture
def boss(make_user: Callable[..., User]) -> User:
    """Manages the library and the installation."""
    return make_user(
        "boss",
        *("category.manage", "kpn.manage", "part.view", "part.draft", "import.run"),
        *("user.manage", "audit.view", "price.manage"),
    )


@pytest.fixture
def viewer(make_user: Callable[..., User]) -> User:
    return make_user("viewer", "part.view", "product.view")


@pytest.fixture
def nobody(make_user: Callable[..., User]) -> User:
    return make_user("nobody")


@pytest.fixture
def resistors(boss: User) -> Category:
    return create_category(boss, code="1102", name="Resistors")


@pytest.fixture
def draft_part(ada: User, resistors: Category) -> Part:
    return world.new_part(ada, resistors, "Resistor")


@pytest.fixture
def part(ada: User, ben: User, resistors: Category) -> Part:
    """An approved part without MPNs."""
    return world.approved_part(ada, ben, resistors, "Resistor")
