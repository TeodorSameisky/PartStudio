"""Products and what they contain."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from django.db.models import Count
from django.http import HttpResponse
from ninja import File, Query, Router, UploadedFile
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.core.text import plain
from partstudio.domain.parts.queries import find_parts
from partstudio.domain.products import pictures, products
from partstudio.domain.products.models import (
    Lifecycle,
    Pcb,
    Product,
    ProductPart,
    ProductPcb,
    Tag,
)
from partstudio.domain.products.queries import CURRENT, events_of_product, find_products
from partstudio.domain.products.usage import current_revision
from partstudio.interfaces.api.audit import AuditEntry, history
from partstudio.interfaces.api.auth import Request
from partstudio.interfaces.api.common import PcbRevisionRef, ProductRef, Reason, revision_ref
from partstudio.interfaces.api.errors import NamedRef
from partstudio.interfaces.api.files import content_of, send_picture
from partstudio.interfaces.api.paging import Page, PageQuery, page_of_rows
from partstudio.platform.identity.access import require
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Products"])


# --- List ------------------------------------------------------------------


class ProductRow(ProductRef):
    description: str
    tags: list[str]
    picture: UUID | None
    pcbs: list[NamedRef]


class ProductQuery(PageQuery):
    q: str = ""
    lifecycle: str = Field("", description=f"A lifecycle, or “{CURRENT}” for all but discontinued")
    tag: list[str] = Field(default_factory=list)  # a product needs all of them


def _rows(products: Sequence[Product]) -> list[ProductRow]:
    return [
        ProductRow(
            id=product.pk,
            name=product.name,
            lifecycle=Lifecycle(product.lifecycle),
            description=product.description,
            tags=[tag.name for tag in product.tags.all()],
            picture=product.picture_id,
            pcbs=[NamedRef(id=use.pcb.pk, name=use.pcb.name) for use in product.pcbs.all()],
        )
        for product in products
    ]


@router.get("/products", response=Page[ProductRow])
def list_products(request: Request, query: Query[ProductQuery]) -> Page[ProductRow]:
    require(request.user, Privilege.PRODUCT_VIEW)
    lifecycle = query.lifecycle if query.lifecycle in (*Lifecycle.values, CURRENT) else ""
    found = find_products(query=query.q.strip(), lifecycle=lifecycle, tags=query.tag)
    return page_of_rows(found.prefetch_related("pcbs__pcb"), query, _rows)


class TagInfo(BaseModel):
    name: str
    products: int


@router.get("/tags", response=list[TagInfo])
def list_tags(request: Request) -> list[TagInfo]:
    require(request.user, Privilege.PRODUCT_VIEW)
    tags = Tag.objects.annotate(size=Count("products")).order_by("name")
    return [TagInfo(name=tag.name, products=tag.size) for tag in tags]


# --- One product -----------------------------------------------------------


class ProductBoard(BaseModel):
    id: UUID  # of the use
    pcb: NamedRef
    description: str
    repository_url: str
    picture: UUID | None
    revision: PcbRevisionRef  # what is built now
    quantity: int


class ProductPartRow(BaseModel):
    id: UUID  # of the use
    kpn: str
    description: str
    approved: bool
    warning: str
    quantity: str


class ProductDetail(ProductRef):
    description: str
    tags: list[str]
    picture: UUID | None
    version: int
    boards: list[ProductBoard]
    parts: list[ProductPartRow]
    can_edit: bool
    can_add_parts: bool


def _detail(user: User, pk: UUID) -> ProductDetail:
    product = get(Product, pk=pk)
    boards = product.pcbs.select_related("pcb__current__pcb").order_by("pcb__name")
    uses = product.parts.select_related("part__shown", "part__replaced_by")
    may_edit = user.may(Privilege.PRODUCT_EDIT)
    return ProductDetail(
        id=product.pk,
        name=product.name,
        lifecycle=Lifecycle(product.lifecycle),
        description=product.description,
        tags=[tag.name for tag in product.tags.all()],
        picture=product.picture_id,
        version=product.version,
        boards=[
            ProductBoard(
                id=use.pk,
                pcb=NamedRef(id=use.pcb.pk, name=use.pcb.name),
                description=use.pcb.description,
                repository_url=use.pcb.repository_url,
                picture=use.pcb.picture_id,
                revision=revision_ref(current_revision(use.pcb)),
                quantity=use.quantity,
            )
            for use in boards
        ],
        parts=[
            ProductPartRow(
                id=use.pk,
                kpn=use.part.kpn,
                description=use.part.shown.description,
                approved=use.part.current_id is not None,
                warning=use.part.warning,
                quantity=plain(use.quantity),
            )
            for use in uses
        ],
        can_edit=may_edit,
        can_add_parts=may_edit and user.may(Privilege.PART_VIEW),
    )


@router.get("/products/{uuid:product_id}", response=ProductDetail)
def get_product(request: Request, product_id: UUID) -> ProductDetail:
    require(request.user, Privilege.PRODUCT_VIEW)
    return _detail(request.user, product_id)


class ProductData(BaseModel):
    name: str
    lifecycle: Lifecycle = Lifecycle.DEVELOPMENT
    tags: list[str] = Field(default_factory=list)
    description: str = ""


class ProductChange(ProductData):
    version: int
    reason: str = ""


def _details(data: ProductData) -> products.ProductDetails:
    return products.ProductDetails(data.name, data.lifecycle, tuple(data.tags), data.description)


@router.post("/products", response={201: ProductDetail})
def create_product(request: Request, data: ProductData) -> ProductDetail:
    return _detail(request.user, products.create_product(request.user, _details(data)).pk)


@router.put("/products/{uuid:product_id}", response=ProductDetail)
def update_product(request: Request, product_id: UUID, data: ProductChange) -> ProductDetail:
    product = get(Product, pk=product_id)
    products.update_product(request.user, product, data.version, _details(data), reason=data.reason)
    return _detail(request.user, product_id)


@router.get("/products/{uuid:product_id}/history", response=Page[AuditEntry])
def get_product_history(
    request: Request, product_id: UUID, query: Query[PageQuery]
) -> Page[AuditEntry]:
    require(request.user, Privilege.PRODUCT_VIEW)
    return history(request.user, events_of_product(get(Product, pk=product_id)), query)


# --- Its picture -----------------------------------------------------------


@router.get("/products/{uuid:product_id}/picture", response={200: None})
def get_product_picture(request: Request, product_id: UUID, small: bool = False) -> HttpResponse:
    """Add its ID as `v`, so that a new picture has another address."""
    require(request.user, Privilege.PRODUCT_VIEW)
    product = get(Product.objects.select_related("picture"), pk=product_id)
    return send_picture(product.picture, small=small)


@router.post("/products/{uuid:product_id}/picture", response=ProductDetail)
def set_product_picture(
    request: Request, product_id: UUID, picture: File[UploadedFile]
) -> ProductDetail:
    pictures.set_picture(request.user, get(Product, pk=product_id), content_of(picture))
    return _detail(request.user, product_id)


@router.delete("/products/{uuid:product_id}/picture", response={204: None})
def remove_product_picture(request: Request, product_id: UUID) -> HttpResponse:
    pictures.remove_picture(request.user, get(Product, pk=product_id))
    return HttpResponse(status=204)


# --- What it contains ------------------------------------------------------


class AddBoard(Reason):
    pcb_id: UUID
    quantity: int = Field(1, ge=1, le=9999)


@router.get("/products/{uuid:product_id}/free-pcbs", response=list[NamedRef])
def list_free_pcbs(request: Request, product_id: UUID) -> list[NamedRef]:
    """PCBs that can be added: they have a revision and are not in the product yet."""
    require(request.user, Privilege.PRODUCT_EDIT)
    used = ProductPcb.objects.filter(product=product_id).values("pcb")
    free = Pcb.objects.filter(current__isnull=False).exclude(pk__in=used)
    return [NamedRef(id=pcb.pk, name=pcb.name) for pcb in free]


@router.post("/products/{uuid:product_id}/pcbs", response={201: ProductDetail})
def add_board(request: Request, product_id: UUID, data: AddBoard) -> ProductDetail:
    product, pcb = get(Product, pk=product_id), get(Pcb, pk=data.pcb_id)
    products.add_pcb(request.user, product, pcb, quantity=data.quantity, reason=data.reason)
    return _detail(request.user, product_id)


class PartSuggestion(BaseModel):
    kpn: str
    description: str


@router.get("/products/{uuid:product_id}/part-suggestions", response=list[PartSuggestion])
def suggest_product_parts(request: Request, product_id: UUID, q: str = "") -> list[PartSuggestion]:
    require(request.user, Privilege.PRODUCT_EDIT)
    require(request.user, Privilege.PART_VIEW)
    if not q.strip():
        return []
    used = ProductPart.objects.filter(product=product_id).values("part")
    parts = find_parts(query=q.strip(), usable=True).exclude(pk__in=used)[:8]
    return [PartSuggestion(kpn=part.kpn, description=part.shown.description) for part in parts]


class AddPart(Reason):
    kpn: str
    quantity: Decimal = Decimal(1)


@router.post("/products/{uuid:product_id}/parts", response={201: ProductDetail})
def add_product_part(request: Request, product_id: UUID, data: AddPart) -> ProductDetail:
    """For parts that are not on a PCB, such as a heatsink or an enclosure."""
    require(request.user, Privilege.PART_VIEW)
    product = get(Product, pk=product_id)
    products.add_part(request.user, product, data.kpn, quantity=data.quantity, reason=data.reason)
    return _detail(request.user, product_id)


class NewQuantity(Reason):
    quantity: Decimal


def _board_use(pk: UUID) -> ProductPcb:
    return get(ProductPcb.objects.select_related("product", "pcb"), pk=pk)


def _part_use(pk: UUID) -> ProductPart:
    return get(ProductPart.objects.select_related("product", "part"), pk=pk)


@router.patch("/product-pcbs/{uuid:use_id}", response=ProductDetail)
def change_board(request: Request, use_id: UUID, data: NewQuantity) -> ProductDetail:
    use = _board_use(use_id)
    products.change_quantity(request.user, use, data.quantity, reason=data.reason)
    return _detail(request.user, use.product.pk)


@router.post("/product-pcbs/{uuid:use_id}/remove", response=ProductDetail)
def remove_board(request: Request, use_id: UUID, data: Reason) -> ProductDetail:
    use = _board_use(use_id)
    products.remove_use(request.user, use, reason=data.reason)
    return _detail(request.user, use.product.pk)


@router.patch("/product-parts/{uuid:use_id}", response=ProductDetail)
def change_product_part(request: Request, use_id: UUID, data: NewQuantity) -> ProductDetail:
    use = _part_use(use_id)
    products.change_quantity(request.user, use, data.quantity, reason=data.reason)
    return _detail(request.user, use.product.pk)


@router.post("/product-parts/{uuid:use_id}/remove", response=ProductDetail)
def remove_product_part(request: Request, use_id: UUID, data: Reason) -> ProductDetail:
    use = _part_use(use_id)
    products.remove_use(request.user, use, reason=data.reason)
    return _detail(request.user, use.product.pk)
