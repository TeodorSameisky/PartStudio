from django.apps import AppConfig


class ProductsConfig(AppConfig):
    name = "partstudio.domain.products"
    label = "products"

    def ready(self) -> None:
        from partstudio.domain.products.pcbs import PcbWorkflow
        from partstudio.platform.audit.vocabulary import describe
        from partstudio.platform.reviews.workflow import register

        register(PcbWorkflow())
        describe(
            "products",
            "Products and PCBs",
            types={"product", "pcb", "product_family"},
            actions={
                "product.created": "Product created",
                "product.changed": "Product changed",
                "product.pcb_added": "PCB added to a product",
                "product.pcb_changed": "Number of PCBs changed",
                "product.pcb_removed": "PCB removed from a product",
                "product.part_added": "Part added to a product",
                "product.part_changed": "Number of parts changed",
                "product.part_removed": "Part removed from a product",
                "product.picture_set": "Picture changed",
                "product.picture_removed": "Picture removed",
                "pcb.created": "PCB created",
                "pcb.changed": "PCB changed",
                "pcb.picture_set": "Picture changed",
                "pcb.picture_removed": "Picture removed",
                "pcb_revision.started": "PCB revision started",
                "pcb_revision.edited": "PCB draft changed",
                "pcb_revision.bom_uploaded": "BOM uploaded",
                "pcb_revision.file_added": "File added",
                "pcb_revision.file_removed": "File removed",
                "pcb_revision.bom_downloaded": "BOM with MPNs downloaded",
                # Families became tags in the first version. Their events are still in the log.
                "product_family.created": "Product family created",
                "product_family.changed": "Product family changed",
            },
        )
