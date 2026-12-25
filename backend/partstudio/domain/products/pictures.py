"""Pictures of products and PCBs."""

from typing import IO

from django.db import transaction

from partstudio.core.models import lock
from partstudio.domain.products.models import Pcb, Product
from partstudio.platform.audit.log import record
from partstudio.platform.files.pictures import read_picture
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


@transaction.atomic
def set_picture[T: (Product, Pcb)](actor: User, item: T, upload: IO[bytes]) -> T:
    """The earlier picture is deleted for good."""
    require(actor, Privilege.PRODUCT_EDIT)
    picture = read_picture(upload)
    item = lock(item)
    earlier = item.picture
    picture.save()
    item.picture = picture
    item.save(update_fields=["picture"])
    if earlier:
        earlier.delete()
    record(actor, f"{item.AUDIT_TYPE}.picture_set", item)
    return item


@transaction.atomic
def remove_picture[T: (Product, Pcb)](actor: User, item: T) -> T:
    require(actor, Privilege.PRODUCT_EDIT)
    item = lock(item)
    if item.picture:
        item.picture.delete()  # sets the reference to nothing
        item.refresh_from_db()
        record(actor, f"{item.AUDIT_TYPE}.picture_removed", item)
    return item
