"""Categories and their parameters. Everybody uses them, administrators maintain them."""

from uuid import UUID

from django.db.models import Exists, OuterRef
from django.http import HttpResponse
from ninja import Router
from pydantic import BaseModel, Field

from partstudio.core.models import get
from partstudio.domain.parts import categories
from partstudio.domain.parts.models import Category, Parameter, ParameterKind, ParameterValue
from partstudio.domain.parts.parameters import delete_parameter, save_parameter
from partstudio.domain.parts.queries import find_parts, number_of_parts
from partstudio.interfaces.api.auth import IN_KICAD, Request
from partstudio.platform.identity.access import require
from partstudio.platform.identity.privileges import Privilege

router = Router(tags=["Categories"])


class ParameterInfo(BaseModel):
    id: UUID
    name: str
    kind: ParameterKind
    unit: str
    choices: list[str]
    required: bool
    active: bool
    position: int


class CategoryInfo(BaseModel):
    """What lists, filters and forms need."""

    code: str
    name: str
    description: str
    active: bool  # accepts new parts
    parts: int
    parameters: list[ParameterInfo]  # in use


class ParameterDetail(ParameterInfo):
    has_values: bool  # so its kind and unit are fixed


class CategoryDetail(BaseModel):
    """What its administration needs, also parameters that are not in use any more."""

    code: str
    name: str
    description: str
    active: bool
    parts: int
    parameters: list[ParameterDetail]


def parameter_info(parameter: Parameter) -> ParameterInfo:
    return ParameterInfo(
        id=parameter.pk,
        name=parameter.name,
        kind=ParameterKind(parameter.kind),
        unit=parameter.unit,
        choices=parameter.choices,
        required=parameter.required,
        active=parameter.active,
        position=parameter.position,
    )


@router.get("/categories", response=list[CategoryInfo], auth=IN_KICAD)
def list_categories(request: Request) -> list[CategoryInfo]:
    require(request.user, Privilege.PART_VIEW)
    found = Category.objects.prefetch_related("parameters")
    return [
        CategoryInfo(
            code=category.code,
            name=category.name,
            description=category.description,
            active=category.active,
            parts=category.size,
            parameters=[parameter_info(one) for one in category.parameters.all() if one.active],
        )
        for category in found.annotate(size=number_of_parts()).order_by("code")
    ]


def _detail(category: Category) -> CategoryDetail:
    values = ParameterValue.objects.filter(parameter=OuterRef("pk"))
    parameters = Parameter.objects.filter(category=category).annotate(filled=Exists(values))
    return CategoryDetail(
        code=category.code,
        name=category.name,
        description=category.description,
        active=category.active,
        parts=find_parts(category=category).count(),
        parameters=[
            ParameterDetail(**dict(parameter_info(one)), has_values=one.filled)
            for one in parameters
        ],
    )


class CategoryData(BaseModel):
    name: str
    description: str = ""
    active: bool = True


class NewCategory(CategoryData):
    code: str


@router.post("/categories", response={201: CategoryDetail})
def create_category(request: Request, data: NewCategory) -> CategoryDetail:
    return _detail(categories.create_category(request.user, **dict(data)))


@router.get("/categories/{code}", response=CategoryDetail)
def get_category(request: Request, code: str) -> CategoryDetail:
    require(request.user, Privilege.CATEGORY_MANAGE)
    return _detail(get(Category, code=code))


@router.put("/categories/{code}", response=CategoryDetail)
def update_category(request: Request, code: str, data: CategoryData) -> CategoryDetail:
    category = get(Category, code=code)
    return _detail(categories.update_category(request.user, category, **dict(data)))


# --- Parameters ------------------------------------------------------------


class ParameterData(BaseModel):
    name: str
    kind: ParameterKind
    unit: str = ""
    choices: list[str] = Field(default_factory=list)
    required: bool = False
    active: bool = True
    position: int | None = Field(None, ge=0, le=1000)


@router.post("/categories/{code}/parameters", response={201: CategoryDetail})
def create_parameter(request: Request, code: str, data: ParameterData) -> CategoryDetail:
    category = get(Category, code=code)
    save_parameter(request.user, category, **dict(data))
    return _detail(category)


@router.put("/parameters/{uuid:parameter_id}", response=CategoryDetail)
def update_parameter(request: Request, parameter_id: UUID, data: ParameterData) -> CategoryDetail:
    parameter = get(Parameter.objects.select_related("category"), pk=parameter_id)
    save_parameter(request.user, parameter.category, parameter, **dict(data))
    return _detail(parameter.category)


@router.delete("/parameters/{uuid:parameter_id}", response={204: None})
def remove_parameter(request: Request, parameter_id: UUID) -> HttpResponse:
    parameter = get(Parameter.objects.select_related("category"), pk=parameter_id)
    delete_parameter(request.user, parameter)
    return HttpResponse(status=204)
