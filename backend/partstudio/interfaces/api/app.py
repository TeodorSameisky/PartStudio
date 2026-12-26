"""Joins the operations of all files to one API."""

from typing import Any

from django.http import HttpRequest
from django.urls import register_converter
from django.urls.converters import StringConverter
from ninja import NinjaAPI
from ninja.operation import Operation

from partstudio.interfaces.api import (
    audit,
    avl,
    cad,
    categories,
    components,
    connections,
    costs,
    errors,
    insights,
    jobs,
    kicad,
    library,
    manufacturers,
    mpns,
    offers,
    organisations,
    parts,
    pcbs,
    people,
    pricing,
    products,
    reviews,
    security_keys,
    session,
)
from partstudio.interfaces.api.auth import IN_BROWSER
from partstudio.interfaces.links import from_address, in_address

PREFIX = "/api/v1"


class PartNumber(StringConverter):
    """{number:kpn} in the path of an operation, written as in the address of the part's page."""

    def to_python(self, value: str) -> str:
        return from_address(value)

    def to_url(self, value: str) -> str:
        return in_address(value)


register_converter(PartNumber, "number")


class Api(NinjaAPI):
    def get_openapi_operation_id(self, operation: Operation) -> str:
        return operation.view_func.__name__


# Every operation needs a session, except for the few that KiCad's panel can use too.
api = Api(
    title="PartStudio",
    version="1",
    auth=IN_BROWSER,
    docs_url=None,
    openapi_url=None,
    urls_namespace="api",
)
errors.register(api)
for module in (
    session,
    security_keys,
    reviews,
    parts,
    cad,
    library,
    avl,
    mpns,
    manufacturers,
    categories,
    organisations,
    products,
    pcbs,
    costs,
    offers,
    pricing,
    insights,
    people,
    connections,
    kicad,
    components,
    jobs,
    audit,
):
    api.add_router("", module.router)


def schema() -> dict[str, Any]:
    """The OpenAPI description. The types of the app are made from it."""
    found: dict[str, Any] = dict(api.get_openapi_schema(path_prefix=f"{PREFIX}/"))
    problem = errors.Problem.model_json_schema(ref_template="#/components/schemas/{model}")
    found["components"]["schemas"] |= {**problem.pop("$defs", {}), "Problem": problem}
    failed = {
        "description": "It was not possible. The answer says why.",
        "content": {
            "application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}
        },
    }
    for path in found["paths"].values():
        for operation in path.values():
            operation["responses"]["default"] = failed
    return found


@api.get("/openapi.json", include_in_schema=False)
def get_schema(request: HttpRequest) -> dict[str, Any]:
    """This description, for people who write programs that use the API."""
    return schema()
