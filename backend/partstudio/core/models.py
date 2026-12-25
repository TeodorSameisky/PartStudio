"""Base classes and helpers for database records."""

import uuid
from typing import Self

from django.core.exceptions import ValidationError
from django.db import models

from partstudio.core.errors import Invalid, Missing, Outdated


class Record(models.Model):
    """Has a random ID, which is the same in every installation it is copied to."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True

    def save_checked(self, *, exclude: tuple[str, ...] = ()) -> Self:
        """Save, or raise Invalid with a text for every wrong field."""
        try:
            self.full_clean(exclude=exclude)
        except ValidationError as error:
            raise Invalid.from_model(error) from error
        self.save()
        return self


def lock[T: models.Model](item: T, version: int | None = None) -> T:
    """The current record, which nobody else can change until the transaction ends.

    With a version, it must still be the one that the person has seen.
    """
    # `type(item)` would be wrong for `request.user`, which is only a wrapper.
    model: type[T] = item._meta.model  # type: ignore[assignment]
    found = model._default_manager.select_for_update(of=("self",)).filter(pk=item.pk).first()
    if found is None:
        raise Missing(f"This {model._meta.verbose_name} no longer exists.")
    if version is not None and getattr(found, "version", None) != version:
        raise Outdated()
    return found


def get[T: models.Model](source: type[T] | models.QuerySet[T], **wanted: object) -> T:
    """One record, or Missing."""
    rows = source if isinstance(source, models.QuerySet) else source._default_manager.all()
    found = rows.filter(**wanted).first()
    if found is None:
        raise Missing(f"This {rows.model._meta.verbose_name} does not exist.")
    return found
