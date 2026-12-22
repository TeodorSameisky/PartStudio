"""The fixed list of privileges. Roles, stored in the database, combine them."""

from django.db import models


class Privilege(models.TextChoices):
    PART_VIEW = "part.view", "View parts"
    PART_DRAFT = "part.draft", "Create and edit part drafts"
    PART_SUBMIT = "part.submit", "Submit parts for approval"
    PART_APPROVE = "part.approve", "Approve parts"
    CAD_VIEW = "cad.view", "View CAD data"
    CAD_DOWNLOAD = "cad.download", "Download CAD files"
    CAD_DRAFT = "cad.draft", "Create and edit CAD drafts"
    CAD_APPROVE = "cad.approve", "Approve CAD data"
    SOURCE_DRAFT = "source.draft", "Maintain MPNs and propose them for parts"
    SOURCE_APPROVE = "source.approve", "Approve MPNs and their use in parts"
    PRODUCT_VIEW = "product.view", "View products, PCBs and where parts are used"
    PRODUCT_DOWNLOAD = "product.download", "Download manufacturing files"
    PRODUCT_EDIT = "product.edit", "Edit products, families and PCB drafts"
    PRODUCT_RELEASE = "product.release", "Release PCB revisions"
    COST_VIEW = "cost.view", "View offers, price lists and BOM costs"
    COST_EDIT = "cost.edit", "Enter offers and import price lists"
    PARITY_VIEW = "parity.view", "View library parity"
    PARITY_VERIFY = "parity.verify", "Verify library parity"
    IMPORT_RUN = "import.run", "Import libraries and enter existing part numbers"
    EXPORT_RUN = "export.run", "Export data"
    KPN_MANAGE = "kpn.manage", "Reserve part numbers"
    CATEGORY_MANAGE = "category.manage", "Manage categories and parameters"
    PRICE_MANAGE = "price.manage", "Configure price providers and exchange rates"
    USER_MANAGE = "user.manage", "Manage users and roles (can grant any privilege)"
    AUDIT_VIEW = "audit.view", "View the audit log"


AREAS = {
    "part": "Parts",
    "cad": "CAD data",
    "source": "Manufacturer parts",
    "product": "Products and PCBs",
    "cost": "Costs",
    "parity": "Parity",
    "import": "Import and export",
    "export": "Import and export",
    "kpn": "Administration",
    "category": "Administration",
    "price": "Administration",
    "user": "Administration",
    "audit": "Administration",
}


def by_area():
    grouped = {}
    for privilege in Privilege:
        grouped.setdefault(AREAS[privilege.value.split(".")[0]], []).append(privilege)
    return grouped
