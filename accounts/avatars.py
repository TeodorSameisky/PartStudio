"""Pictures of users."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from PIL import Image

from accounts.models import User, UserAvatar
from accounts.privileges import Privilege
from audit.models import record
from files.pictures import as_webp, key_of, opened

SIDE = 256  # pixels


def _crop(image, center, zoom):
    side = min(image.size) / zoom
    # The square stays inside the picture, whatever was asked for.
    left, top = (
        min(max(middle * length - side / 2, 0), length - side)
        for middle, length in zip(center, image.size, strict=True)
    )
    box = (left, top, left + side, top + side)
    return image.resize((SIDE, SIDE), Image.Resampling.LANCZOS, box=box)


@transaction.atomic
def set_avatar(user, upload, *, center=(0.5, 0.5), zoom=1):
    """People choose only their own picture.

    The center is a share of the upright picture's width and height. A zoom of 1 shows
    the largest square that fits.
    """
    with opened(upload, SIDE * 2 * zoom) as image:
        content = as_webp(_crop(image, center, zoom))
    key = key_of(content)
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.avatar_key != key:
        UserAvatar.objects.update_or_create(user=user, defaults={"content": content})
        user.avatar_key = key
        user.save(update_fields=["avatar_key"])
        record(user, "user.avatar_set", user)
    return user


@transaction.atomic
def remove_avatar(actor, user):
    """The picture is deleted for good. Administrators can remove unsuitable ones."""
    if actor.pk != user.pk and Privilege.USER_MANAGE not in actor.privileges:
        raise PermissionDenied("You may only remove your own picture.")
    user = User.objects.select_for_update().get(pk=user.pk)
    if user.avatar_key:
        UserAvatar.objects.filter(user=user).delete()
        user.avatar_key = ""
        user.save(update_fields=["avatar_key"])
        record(actor, "user.avatar_removed", user)
    return user
