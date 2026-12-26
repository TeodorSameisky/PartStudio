from django.apps import AppConfig


class CadConfig(AppConfig):
    name = "partstudio.domain.cad"
    label = "cad"

    def ready(self) -> None:
        from partstudio.domain.cad.revisions import CadWorkflow
        from partstudio.platform.audit.vocabulary import describe
        from partstudio.platform.reviews.workflow import register

        register(CadWorkflow())
        describe(
            "cad",
            "CAD data",
            types={"library_item"},
            actions={
                "cad_revision.started": "CAD data started",
                "cad_revision.edited": "CAD data changed",
                "cad_revision.files_added": "Symbol or footprint uploaded",
                "cad_revision.file_removed": "Symbol or footprint removed",
            },
        )
