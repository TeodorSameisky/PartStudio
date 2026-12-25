from django.db import models


class JobResult(models.Model):
    """How the last run of a job went, for the administration page."""

    name = models.CharField(primary_key=True, max_length=100)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    message = models.TextField(blank=True)
    failed = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
