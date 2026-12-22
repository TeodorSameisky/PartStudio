import uuid
from functools import cached_property

from django.contrib.auth.models import AbstractUser
from django.db import models

from accounts.privileges import Privilege


class User(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Changes with the picture, so browsers can keep it. Empty: show the initials.
    avatar_key = models.CharField(max_length=16, blank=True, editable=False)

    def __str__(self):
        return self.get_full_name() or self.username

    @cached_property
    def privileges(self):
        """Everything this user may do. Read once per request."""
        if not self.is_active:
            return frozenset()
        if self.is_superuser:  # the emergency administrator
            return frozenset(Privilege.values)
        granted = RolePrivilege.objects.filter(role__assignments__user=self)
        return frozenset(granted.values_list("privilege", flat=True)) & set(Privilege.values)


class UserAvatar(models.Model):
    """Apart from the user, so that lists of people do not load pictures."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True, related_name="+")
    content = models.BinaryField()

    def __str__(self):
        return str(self.user)


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RolePrivilege(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="granted")
    privilege = models.CharField(max_length=50, choices=Privilege.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "privilege"], name="role_privilege_once")
        ]


class UserRole(models.Model):
    class Source(models.TextChoices):
        MANUAL = "manual", "Assigned in PartStudio"
        GROUP = "group", "From a sign-in group"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="assignments")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    source = models.CharField(max_length=10, choices=Source.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "role", "source"], name="user_role_once")
        ]


class GroupMapping(models.Model):
    """Members of this sign-in provider group receive the role when they sign in."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.CharField(
        max_length=200, help_text="Group name in Authentik, or group object ID in Entra ID."
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="mappings")

    class Meta:
        ordering = ["group"]
        constraints = [models.UniqueConstraint(fields=["group", "role"], name="group_mapping_once")]

    def __str__(self):
        return f"{self.group} → {self.role}"
