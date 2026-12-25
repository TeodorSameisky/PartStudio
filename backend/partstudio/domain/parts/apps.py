from django.apps import AppConfig


class PartsConfig(AppConfig):
    name = "partstudio.domain.parts"
    label = "parts"

    def ready(self) -> None:
        from partstudio.domain.parts.avl import MpnUseWorkflow
        from partstudio.domain.parts.revisions import PartWorkflow
        from partstudio.platform.audit.vocabulary import describe
        from partstudio.platform.reviews.workflow import register

        register(PartWorkflow())
        register(MpnUseWorkflow())
        describe(
            "parts",
            "Parts",
            types={"part"},
            actions={
                "part.created": "Part created",
                "part.corrected": "Part number or category corrected",
                "part.do_not_use": "Marked as do not use",
                "part.use_again": "Can be used again",
                "part_revision.started": "Revision started",
                "part_revision.edited": "Draft changed",
            },
        )
        describe(
            "categories",
            "Categories and numbers",
            types={"category", "parameter", "organisation", "reservation"},
            actions={
                "category.created": "Category created",
                "category.changed": "Category changed",
                "parameter.created": "Parameter created",
                "parameter.changed": "Parameter changed",
                "parameter.deleted": "Parameter deleted",
                "organisation.created": "Organisation created",
                "organisation.changed": "Organisation changed",
                "reservation.created": "Numbers reserved",
                "reservation.closed": "Reserved range closed",
                "reservation.deleted": "Reserved range deleted",
            },
        )
