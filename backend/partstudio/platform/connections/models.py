from typing import ClassVar

from django.conf import settings
from django.db import models

from partstudio.core.models import Record
from partstudio.platform.identity.privileges import Privilege


class Connection(Record):
    """One person's connection of one client. Disconnecting deletes it; the log keeps it."""

    AUDIT_TYPE: ClassVar[str] = "connection"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="connections"
    )
    application = models.ForeignKey(
        "oauth2_provider.Application", on_delete=models.CASCADE, related_name="connections"
    )
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "application"], name="connection_once")
        ]

    def __str__(self) -> str:
        return f"{self.name} of {self.user}"


class ConnectionPrivilege(models.Model):
    connection = models.ForeignKey(Connection, on_delete=models.CASCADE, related_name="granted")
    privilege = models.CharField(max_length=50, choices=Privilege.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "privilege"], name="connection_privilege_once"
            )
        ]


class AllowedPrivilege(models.Model):
    """What administrators allow for AI clients at all."""

    AUDIT_TYPE: ClassVar[str] = "connection_policy"

    privilege = models.CharField(max_length=50, choices=Privilege.choices, unique=True)

    def __str__(self) -> str:
        return "Rules for AI clients"
