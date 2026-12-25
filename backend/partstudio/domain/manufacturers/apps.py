from django.apps import AppConfig


class ManufacturersConfig(AppConfig):
    name = "partstudio.domain.manufacturers"
    label = "manufacturers"

    def ready(self) -> None:
        from partstudio.domain.manufacturers.mpns import MpnWorkflow
        from partstudio.platform.audit.vocabulary import describe
        from partstudio.platform.reviews.workflow import register

        register(MpnWorkflow())
        describe(
            "mpns",
            "MPNs",
            types={"manufacturer"},
            actions={
                "mpn.created": "MPN created",
                "mpn.changed": "MPN details changed",
                "mpn.status": "MPN status checked",
                "manufacturer.created": "Manufacturer created",
                "manufacturer.changed": "Manufacturer changed",
                "manufacturer.merged": "Manufacturers merged",
            },
        )
