from django.apps import AppConfig


class WebConfig(AppConfig):
    name = "partstudio.interfaces.web"
    label = "web"

    def ready(self) -> None:
        from partstudio.interfaces.web import checks  # noqa: F401  # registers them
