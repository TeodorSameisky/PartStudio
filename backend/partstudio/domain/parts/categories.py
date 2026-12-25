"""Rules for categories. All organisations use the same ones."""

from typing import Any

from django.db import transaction

from partstudio.core.models import lock
from partstudio.domain.parts.models import Category
from partstudio.platform.audit.log import record, record_change
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


def _state(category: Category) -> dict[str, Any]:
    return {
        "name": category.name,
        "description": category.description,
        "accepts_new_parts": category.active,
    }


@transaction.atomic
def create_category(
    actor: User, *, code: str, name: str, description: str = "", active: bool = True
) -> Category:
    """The code can never be changed, because part numbers can contain it."""
    require(actor, Privilege.CATEGORY_MANAGE)
    category = Category(code=code, name=name.strip(), description=description.strip())
    category.active = active
    category.save_checked()
    record(actor, "category.created", category, after=_state(category))
    return category


@transaction.atomic
def update_category(
    actor: User, category: Category, *, name: str, description: str, active: bool
) -> Category:
    require(actor, Privilege.CATEGORY_MANAGE)
    category = lock(category)
    before = _state(category)
    category.name, category.description = name.strip(), description.strip()
    category.active = active
    category.save_checked()
    record_change(actor, "category.changed", category, before, _state(category))
    return category
