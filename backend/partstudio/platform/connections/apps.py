from django.apps import AppConfig


class ConnectionsConfig(AppConfig):
    name = "partstudio.platform.connections"
    label = "connections"

    def ready(self) -> None:
        from partstudio.platform.audit.vocabulary import describe

        describe(
            "access",
            "Users and access",
            types={"connection", "connection_policy", "tool_key"},
            actions={
                "connection.created": "AI client connected",
                "connection.changed": "AI client connection changed",
                "connection.removed": "AI client disconnected",
                "connection_policy.changed": "Rules for AI clients changed",
                "kicad_panel.created": "Signed in from KiCad's panel",
                "kicad_panel.removed": "KiCad's panel disconnected",
                "tool_key.created": "Computer connected with KiCad",
                "tool_key.removed": "Computer disconnected from KiCad",
            },
        )
