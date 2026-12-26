"""Turns errors into answers. Every failed request has the same form, see `Problem`."""

import logging
from collections.abc import Iterable, Mapping
from http import HTTPStatus
from typing import Any
from uuid import UUID

from django.core.exceptions import SuspiciousOperation
from django.db import DataError, IntegrityError
from django.http import HttpRequest, HttpResponse
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, HttpError, ValidationError
from pydantic import BaseModel

from partstudio.core.context import request_id
from partstudio.core.errors import (
    Conflict,
    Denied,
    DomainError,
    Invalid,
    Missing,
    NeedsConfirmation,
    Unavailable,
)

logger = logging.getLogger(__name__)


class NamedRef(BaseModel):
    id: UUID
    name: str


class Problem(BaseModel):
    """Why a request failed (RFC 9457). The texts are written for the person."""

    title: str
    status: int
    code: str  # for programs
    detail: str
    request_id: str  # in every log line about this request
    fields: dict[str, list[str]]  # what is wrong with single inputs
    rows: list[str]  # what is wrong in an uploaded file
    doubts: list[str]  # what the person has to confirm
    similar: list[NamedRef]  # known items that may be meant instead
    choices: list[str]  # names in an uploaded file, one of which has to be chosen


STATUS: dict[type[DomainError], int] = {
    Denied: 403,
    Missing: 404,
    Conflict: 409,
    Invalid: 422,
    Unavailable: 503,
}


def answer(
    status: int,
    code: str,
    detail: str,
    *,
    fields: Mapping[str, list[str]] | None = None,
    rows: Iterable[str] = (),
    doubts: Iterable[str] = (),
    similar: Iterable[NamedRef] = (),
    choices: Iterable[str] = (),
) -> HttpResponse:
    problem = Problem(
        title=HTTPStatus(status).phrase,
        status=status,
        code=code,
        detail=detail,
        request_id=request_id.get(),
        fields=dict(fields or {}),
        rows=list(rows),
        doubts=list(doubts),
        similar=list(similar),
        choices=list(choices),
    )
    return HttpResponse(
        problem.model_dump_json(), status=status, content_type="application/problem+json"
    )


def _of_rule(request: HttpRequest, error: DomainError) -> HttpResponse:
    status = next((STATUS[kind] for kind in type(error).__mro__ if kind in STATUS), 400)
    invalid = error if isinstance(error, Invalid) else None
    unsure = error if isinstance(error, NeedsConfirmation) else None
    return answer(
        status,
        error.code,
        error.message,
        fields=invalid.fields if invalid else None,
        rows=invalid.rows if invalid else (),
        doubts=unsure.doubts if unsure else (),
        similar=[
            NamedRef(id=UUID(maker["id"]), name=maker["name"])
            for maker in (unsure.details.get("manufacturers", []) if unsure else [])
        ],
        choices=unsure.details.get("symbols", ()) if unsure else (),
    )


# --- Input that does not fit the schema ------------------------------------

_WORDS = {
    "missing": "This is needed.",
    "string_too_short": "This is needed.",
    "string_too_long": "Use at most {max_length} characters.",
    "enum": "Choose one of the listed values.",
    "uuid_parsing": "Choose one of the listed values.",
    "int_parsing": "Enter a whole number.",
    "int_from_float": "Enter a whole number.",
    "decimal_parsing": "Enter a number.",
    "decimal_max_places": "Use at most {decimal_places} decimal places.",
    "float_parsing": "Enter a number.",
    "date_from_datetime_parsing": "Enter a date.",
    "date_from_datetime_inexact": "Enter a date.",
    "greater_than": "Enter a number above {gt}.",
    "greater_than_equal": "Enter at least {ge}.",
    "less_than_equal": "Enter at most {le}.",
}


def _text(error: Mapping[str, Any]) -> str:
    words = _WORDS.get(error["type"])
    if words is None:
        return f"{error['msg']}."
    limits = error.get("ctx", {})
    return words.format(**{key: _limit(value) for key, value in limits.items()})


def _limit(value: Any) -> Any:
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _name(place: Iterable[Any]) -> str:
    """("body", "data", "reason") is the input “reason”."""
    source, *names = (str(name) for name in place)
    if source == "body" or len(names) > 1:
        names = names[1:]  # what the function calls its parameter
    return ".".join(names)


def _of_input(request: HttpRequest, error: ValidationError) -> HttpResponse:
    fields: dict[str, list[str]] = {}
    for one in error.errors:
        fields.setdefault(_name(one["loc"]), []).append(_text(one))
    name, texts = next(iter(fields.items()))
    detail = f"{name}: {texts[0]}" if name else texts[0]
    return answer(422, "invalid", detail, fields={key: fields[key] for key in fields if key})


# --- Everything else -------------------------------------------------------


def _not_signed_in(request: HttpRequest, error: AuthenticationError) -> HttpResponse:
    return answer(401, "signed_out", "Sign in to continue.")


def _of_framework(request: HttpRequest, error: HttpError) -> HttpResponse:
    if error.status_code == 403:  # the only one there is: a wrong or missing CSRF token
        text = "Your session has changed. Reload the page and try again."
        return answer(403, "csrf", text)
    return answer(error.status_code, "bad_request", error.message)


def _refused_by_database(request: HttpRequest, error: IntegrityError) -> HttpResponse:
    """Two people did the same at once, or a protected record would change."""
    logger.warning("The database refused a change", exc_info=error)
    text = "This does not fit to a change that was just made. Reload and try again."
    return answer(409, Conflict.code, text)


def _not_storable(request: HttpRequest, error: DataError) -> HttpResponse:
    """Text with a NUL character, or a number that is larger than its column."""
    logger.warning("The database cannot store a value", exc_info=error)
    text = "A value is too large or contains a character that cannot be stored."
    return answer(422, Invalid.code, text)


def _suspicious(request: HttpRequest, error: SuspiciousOperation) -> HttpResponse:
    logger.warning("Refused a request: %s", error)
    return answer(400, "bad_request", "This request cannot be used.")


def _unexpected(request: HttpRequest, error: Exception) -> HttpResponse:
    raise error  # Django logs it and calls `server_error`


_HANDLERS: Mapping[type[Exception], Any] = {
    DomainError: _of_rule,
    ValidationError: _of_input,
    AuthenticationError: _not_signed_in,
    HttpError: _of_framework,
    IntegrityError: _refused_by_database,
    DataError: _not_storable,
    SuspiciousOperation: _suspicious,
    Exception: _unexpected,
}


def register(api: NinjaAPI) -> None:
    for kind, handler in _HANDLERS.items():
        api.add_exception_handler(kind, handler)


def unknown_address(request: HttpRequest) -> HttpResponse:
    return answer(404, Missing.code, "The API has no such address.")


def server_error(request: HttpRequest) -> HttpResponse:
    text = "Something went wrong on the server. It was logged. Try again later."
    return answer(500, "server_error", text)
