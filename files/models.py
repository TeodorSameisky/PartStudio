from django.core.validators import RegexValidator
from django.db import models


class StoredFile(models.Model):
    """One unique file content. Names and meaning belong to the records that use it."""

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

    def __str__(self):
        return self.sha256
