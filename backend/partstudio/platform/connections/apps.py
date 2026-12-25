from django.apps import AppConfig


class ConnectionsConfig(AppConfig):
    name = "partstudio.platform.connections"
    label = "connections"

    def ready(self) -> None:
        from partstudio.platform.audit.vocabulary import describe

        describe(
            "access",
            "Users and access",
            types={"connection", "connection_policy"},
            actions={
                "connection.created": "AI client connected",
                "connection.changed": "AI client connection changed",
                "connection.removed": "AI client disconnected",
                "connection_policy.changed": "Rules for AI clients changed",
            },
        )
