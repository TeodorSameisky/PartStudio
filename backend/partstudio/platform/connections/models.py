from typing import ClassVar

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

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


class ToolKey(Record):
    """Opens the library for programs on one computer that cannot sign in, such as KiCad.

    Only the checksum of the key is stored. Removing it deletes the record; the log keeps it.
    """

    AUDIT_TYPE: ClassVar[str] = "tool_key"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tool_keys"
    )
    name = models.CharField("name of the computer", max_length=60)
    checksum = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    program = models.CharField(max_length=60, blank=True)  # that used it last, with its version
    # When the package was made that this computer loaded last.
    package_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "computer"
        ordering = [Lower("name")]
        constraints = [
            models.UniqueConstraint(
                "user",
                Lower("name"),
                name="tool_key_once",
                violation_error_message="You already have a computer with this name.",
            )
        ]

    def __str__(self) -> str:
        return self.name


class AllowedPrivilege(models.Model):
    """What administrators allow for AI clients at all."""

    AUDIT_TYPE: ClassVar[str] = "connection_policy"

    privilege = models.CharField(max_length=50, choices=Privilege.choices, unique=True)

    def __str__(self) -> str:
        return "Rules for AI clients"
