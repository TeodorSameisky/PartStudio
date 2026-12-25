from django.apps import AppConfig


class IdentityConfig(AppConfig):
    name = "partstudio.platform.identity"
    label = "identity"

    def ready(self) -> None:
        from partstudio.platform.audit.vocabulary import describe
        from partstudio.platform.identity import sign_in  # noqa: F401  # connects its receiver

        describe(
            "access",
            "Users and access",
            types={"user", "role", "group_mapping"},
            actions={
                "role.created": "Role created",
                "role.changed": "Role changed",
                "role.deleted": "Role deleted",
                "user.changed": "User changed",
                "user.groups_synced": "Roles updated at sign-in",
                "user.picture_set": "Picture changed",
                "user.picture_removed": "Picture removed",
                "user.security_key_added": "Security key added",
                "user.security_key_removed": "Security key removed",
                "group_mapping.created": "Group mapping created",
                "group_mapping.deleted": "Group mapping deleted",
            },
        )
