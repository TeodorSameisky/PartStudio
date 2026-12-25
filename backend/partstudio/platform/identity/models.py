import uuid
from collections.abc import Iterable
from functools import cached_property
from typing import ClassVar

from django.contrib.auth.models import AbstractUser
from django.db import models

from partstudio.core.models import Record
from partstudio.platform.files.models import Picture
from partstudio.platform.identity.privileges import Privilege


class User(AbstractUser):
    AUDIT_TYPE: ClassVar[str] = "user"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    picture = models.OneToOneField(
        Picture, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    def __str__(self) -> str:
        return self.get_full_name() or self.username

    @cached_property
    def privileges(self) -> frozenset[str]:
        """Everything this person may do. Read once per request."""
        if not self.is_active:
            return frozenset()
        if self.is_superuser:  # the emergency administrator
            return frozenset(Privilege.values)
        granted = RolePrivilege.objects.filter(role__assignments__user=self)
        return frozenset(granted.values_list("privilege", flat=True)) & set(Privilege.values)

    def may(self, privilege: Privilege) -> bool:
        return privilege.value in self.privileges

    def limited_to(self, privileges: Iterable[str]) -> "User":
        """The same person with at most these privileges, for example for an AI client."""
        limited = User.objects.get(pk=self.pk)
        # A cached property can be set before it is read for the first time.
        limited.__dict__["privileges"] = self.privileges & frozenset(privileges)
        return limited


class Role(Record):
    AUDIT_TYPE: ClassVar[str] = "role"

    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class RolePrivilege(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="granted")
    privilege = models.CharField(max_length=50, choices=Privilege.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "privilege"], name="role_privilege_once")
        ]


class RoleSource(models.TextChoices):
    MANUAL = "manual", "Assigned in PartStudio"
    GROUP = "group", "From a sign-in group"


class RoleAssignment(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="assignments")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    source = models.CharField(max_length=10, choices=RoleSource.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "role", "source"], name="role_assignment_once")
        ]


class GroupMapping(Record):
    """Members of this group of the sign-in provider receive the role when they sign in."""

    AUDIT_TYPE: ClassVar[str] = "group_mapping"

    # The name in Authentik, or the object ID in Entra ID.
    group = models.CharField(max_length=200)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="mappings")

    class Meta:
        ordering = ["group"]
        constraints = [models.UniqueConstraint(fields=["group", "role"], name="group_mapping_once")]

    def __str__(self) -> str:
        return f"{self.group} → {self.role}"
