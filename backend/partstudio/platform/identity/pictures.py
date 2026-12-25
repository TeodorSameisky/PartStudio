"""Pictures of people."""

from typing import IO

from django.db import transaction

from partstudio.core.errors import Denied
from partstudio.core.models import lock
from partstudio.platform.audit.log import record
from partstudio.platform.files.pictures import read_avatar
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege


@transaction.atomic
def set_picture(
    user: User, upload: IO[bytes], *, center: tuple[float, float] = (0.5, 0.5), zoom: float = 1
) -> User:
    """People choose only their own picture. The earlier one is deleted for good."""
    picture = read_avatar(upload, center=center, zoom=zoom)
    user = lock(user)
    earlier = user.picture
    picture.save()
    user.picture = picture
    user.save(update_fields=["picture"])
    if earlier:
        earlier.delete()
    record(user, "user.picture_set", user)
    return user


@transaction.atomic
def remove_picture(actor: User, user: User) -> User:
    """Administrators can remove unsuitable ones."""
    if actor.pk != user.pk and not actor.may(Privilege.USER_MANAGE):
        raise Denied("You may only remove your own picture.")
    user = lock(user)
    if user.picture:
        user.picture.delete()  # sets the reference to nothing
        user.refresh_from_db()
        record(actor, "user.picture_removed", user)
    return user
