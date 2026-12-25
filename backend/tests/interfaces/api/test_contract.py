"""What holds for every operation of the API."""

import json
import re
import uuid
from collections import Counter
from typing import Any

import pytest
from django.conf import settings
from django.test import Client
from pydantic import BaseModel

from partstudio.interfaces.api.app import api, schema
from tests.interfaces.api.client import Api

# Everybody who is signed in may ask these. They answer with what the person may see.
FOR_EVERYONE = {
    "get_session",
    "list_privileges",
    "get_person_picture",
    "get_inbox",
    "count_reviews",
    "search_everything",
    "list_connections",
    "list_security_keys",
}


def operations() -> list[Any]:
    found = [
        pytest.param(method.upper(), path, details, id=details["operationId"])
        for path, methods in schema()["paths"].items()
        for method, details in methods.items()
    ]
    assert len(found) > 100
    return found


def address(path: str) -> str:
    """With IDs that do not exist."""
    path = path.replace("{kind}", "part_revision").replace("{kpn}", "9999-999")
    path = path.replace("{key_id}", "0")  # allauth counts them
    return re.sub(r"\{\w+_id\}", str(uuid.uuid4()), path).replace("{", "").replace("}", "")


def test_the_app_was_built_for_this_api() -> None:
    """Otherwise run "manage.py export_api ../frontend/openapi.json", then "npm run api"."""
    described = json.loads(json.dumps(schema(), default=str))
    kept = settings.PROJECT_DIR / "frontend" / "openapi.json"
    assert json.loads(kept.read_text(encoding="utf-8")) == described


@pytest.mark.parametrize(("method", "path", "details"), operations())
def test_every_operation_needs_a_session(db, method, path, details) -> None:
    response = Client().generic(method, address(path), "{}", content_type="application/json")
    assert response.status_code == 401
    assert response["Content-Type"] == "application/problem+json"
    assert response.json()["code"] == "signed_out"


@pytest.mark.parametrize(("method", "path", "details"), operations())
def test_reading_needs_a_privilege(nobody, method, path, details) -> None:
    if method != "GET" or details["operationId"] in FOR_EVERYONE:
        return
    answer = Api(nobody).get(address(path).removeprefix("/api/v1"), expect=403)
    assert answer["code"] == "denied" and "You need the privilege" in answer["detail"]


@pytest.mark.parametrize(("method", "path", "details"), operations())
def test_changes_need_the_csrf_token(ada, method, path, details) -> None:
    if method == "GET":
        return
    client = Client(enforce_csrf_checks=True)
    client.force_login(ada)
    response = client.generic(method, address(path), "{}", content_type="application/json")
    assert response.status_code == 403 and response.json()["code"] == "csrf"


def test_a_change_works_with_the_token(ada) -> None:
    client = Client(enforce_csrf_checks=True)
    client.force_login(ada)
    client.get("/")  # sets the cookie, whether the app is built or not
    token = client.cookies["csrftoken"].value
    response = client.post(
        "/api/v1/products",
        json.dumps({"name": "Servo"}),
        content_type="application/json",
        headers={"X-CSRFToken": token},
    )
    assert response.status_code == 201


def test_names_in_the_schema_are_unique() -> None:
    """The framework merges schemas by name, so two with the same name overwrite each other."""
    names = Counter(details.values[2]["operationId"] for details in operations())
    assert [name for name, number in names.items() if number > 1] == []

    found: dict[str, set[type]] = {}

    def collect(kind: Any) -> None:
        if isinstance(kind, type) and issubclass(kind, BaseModel):
            if kind in found.setdefault(kind.__name__, set()):
                return
            found[kind.__name__].add(kind)
            for field in kind.model_fields.values():
                collect(field.annotation)
        elif isinstance(kind, type) and hasattr(kind, "__members__"):
            found.setdefault(kind.__name__, set()).add(kind)
        for inner in getattr(kind, "__args__", ()):
            collect(inner)
        if hasattr(kind, "__value__"):
            collect(kind.__value__)

    for _, router in api._routers:
        for path in router.path_operations.values():
            for operation in path.operations:
                for model in operation.response_models.values():
                    if isinstance(model, type) and issubclass(model, BaseModel):
                        collect(model.model_fields["response"].annotation)
                for source in operation.models:
                    for field in source.model_fields.values():
                        collect(field.annotation)
    assert len(found) > 150
    twice = {name: kinds for name, kinds in found.items() if len(kinds) > 1}
    assert twice == {}


def test_answers_have_no_optional_fields() -> None:
    """Every field of an answer is always there, so the app never has to guess."""
    components = schema()["components"]["schemas"]
    answers: set[str] = set()

    def follow(value: Any) -> None:
        if isinstance(value, dict):
            if ref := value.get("$ref"):
                name = ref.rsplit("/", 1)[1]
                if name not in answers:
                    answers.add(name)
                    follow(components[name])
            for inner in value.values():
                follow(inner)
        elif isinstance(value, list):
            for inner in value:
                follow(inner)

    for one in operations():
        follow(one.values[2]["responses"])
    assert len(answers) > 100
    for name in answers:
        fields = components[name].get("properties", {})
        assert set(fields) == set(components[name].get("required", [])), name


def test_the_description_is_for_signed_in_people(viewer) -> None:
    assert Client().get("/api/v1/openapi.json").status_code == 401
    assert Api(viewer).get("/openapi.json")["info"]["title"] == "PartStudio"


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/v1/nothing", "/api/v2/parts"])
def test_unknown_addresses(viewer, client, path) -> None:
    client.force_login(viewer)
    response = client.get(path)
    assert response.status_code == 404 and response.json()["code"] == "missing"


def test_input_errors_name_the_field(ada) -> None:
    person = Api(ada)
    answer = person.post("/products", {"lifecycle": "old", "tags": "x"}, expect=422)
    assert answer["fields"]["name"] == ["This is needed."]
    assert answer["fields"]["lifecycle"] == ["Choose one of the listed values."]
    assert answer["detail"] == "name: This is needed."
    answer = person.get("/parts", expect=422, page=0)
    assert answer["fields"] == {"page": ["Enter at least 1."]}
    answer = person.get("/parts/1102-001/usage", expect=422, discontinued="perhaps")
    assert list(answer["fields"]) == ["discontinued"]
    broken = person.client.post("/api/v1/products", "{", content_type="application/json")
    assert broken.status_code == 400 and broken.json()["code"] == "bad_request"


def test_an_unexpected_error_has_the_same_form(viewer, monkeypatch, caplog) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("partstudio.platform.reviews.inbox.count_waiting", fail)
    person = Api(viewer)
    person.client.raise_request_exception = False
    answer = person.get("/reviews/count", expect=500)
    assert answer["code"] == "server_error" and "secret" not in str(answer)
    assert answer["request_id"]
    assert "secret detail" in caplog.text


def test_a_value_that_cannot_be_stored_is_explained(ada, resistors) -> None:
    text = "A value is too large or contains a character that cannot be stored."
    assert Api(ada).get("/parts", q="a\0b", expect=422)["detail"] == text
    new = {"category": resistors.code, "description": "a\0b", "notes": "", "values": {}}
    assert Api(ada).post("/parts", new, expect=422)["code"] == "invalid"
