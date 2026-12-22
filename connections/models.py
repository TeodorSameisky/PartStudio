"""AI clients that users connected through MCP, and what each may see."""

import uuid

from django.conf import settings
from django.db import models

from accounts.privileges import Privilege


class Connection(models.Model):
    """One user's connection of one client. Disconnecting deletes it; the audit log keeps it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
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

    def __str__(self):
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

    privilege = models.CharField(max_length=50, choices=Privilege.choices, unique=True)

    def __str__(self):
        return "Rules for AI clients"
