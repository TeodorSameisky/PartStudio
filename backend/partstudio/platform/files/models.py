from django.core.validators import RegexValidator
from django.db import models

from partstudio.core.models import Record


class StoredFile(models.Model):
    """One unique content in object storage. Its name belongs to the records that use it."""

    sha256 = models.CharField(
        primary_key=True, max_length=64, validators=[RegexValidator(r"^[0-9a-f]{64}$")]
    )
    size = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(sha256__regex=r"^[0-9a-f]{64}$"), name="stored_file_sha256"
            )
        ]

    def __str__(self) -> str:
        return self.sha256

    @property
    def checksum(self) -> str:
        """Short, for people and for the audit log."""
        return self.sha256[:12]


class Picture(Record):
    """A small picture of a person, product or board.

    A new picture gets a new record, so browsers can keep what they have loaded. The old one is
    deleted for good.
    """

    content = models.BinaryField()
    thumbnail = models.BinaryField()

    def __str__(self) -> str:
        return str(self.pk)
