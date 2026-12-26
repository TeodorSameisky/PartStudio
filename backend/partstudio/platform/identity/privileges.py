"""The fixed list of privileges. Roles, stored in the database, combine them.

Each one guards something that exists. A new feature brings its own privileges and a migration
that gives them to roles.
"""

from django.db import models


class Privilege(models.TextChoices):
    PART_VIEW = "part.view", "View parts"
    PART_DRAFT = "part.draft", "Create and edit part drafts"
    PART_SUBMIT = "part.submit", "Submit parts for approval"
    PART_APPROVE = "part.approve", "Approve parts"
    SOURCE_DRAFT = "source.draft", "Maintain MPNs and propose them for parts"
    SOURCE_APPROVE = "source.approve", "Approve MPNs and their use in parts"
    CAD_EDIT = "cad.edit", "Upload symbols, footprints and 3D models"
    CAD_APPROVE = "cad.approve", "Approve symbols, footprints and 3D models"
    CAD_DOWNLOAD = "cad.download", "Use the library in an EDA tool"
    PRODUCT_VIEW = "product.view", "View products, PCBs and where parts are used"
    PRODUCT_DOWNLOAD = "product.download", "Download manufacturing files"
    PRODUCT_EDIT = "product.edit", "Edit products and PCB drafts"
    PRODUCT_RELEASE = "product.release", "Release PCB revisions"
    COST_VIEW = "cost.view", "View offers, price lists and BOM costs"
    COST_EDIT = "cost.edit", "Enter offers and import price lists"
    IMPORT_RUN = "import.run", "Enter existing part numbers"
    KPN_MANAGE = "kpn.manage", "Manage organisations and part numbers"
    CATEGORY_MANAGE = "category.manage", "Manage categories and parameters"
    PRICE_MANAGE = "price.manage", "Configure price providers and exchange rates"
    USER_MANAGE = "user.manage", "Manage users and roles (can grant any privilege)"
    AUDIT_VIEW = "audit.view", "View the audit log"


AREAS = {
    "part": "Parts",
    "source": "Manufacturer parts",
    "cad": "CAD data",
    "product": "Products and PCBs",
    "cost": "Costs",
    "import": "Parts",
    "kpn": "Administration",
    "category": "Administration",
    "price": "Administration",
    "user": "Administration",
    "audit": "Administration",
}


def area_of(privilege: Privilege) -> str:
    return AREAS[privilege.value.split(".")[0]]
