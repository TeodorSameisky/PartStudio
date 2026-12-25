"""The list of tools, their arguments, and one way to call them.

A tool is a function with the decorator `tool`. It gets the person, limited to what the
connection may see, and its arguments as a model. Its docstring is what the AI model reads.
"""

import inspect
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

from django.db.models import QuerySet
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from partstudio.core.errors import Denied, Invalid
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

type Facts = dict[str, Any]

MOST_ROWS = 200

# --- Arguments -------------------------------------------------------------


def _storable(text: str) -> str:
    if "\0" in text:
        raise ValueError("This text contains a character that cannot be used")
    return text


Text = Annotated[str, Field(max_length=200), AfterValidator(_storable)]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Paged(Arguments):
    limit: int = Field(50, ge=1, le=MOST_ROWS, description="Most rows to return.")
    offset: int = Field(
        0, ge=0, le=1_000_000, description="Rows to skip, from next_offset of the last answer."
    )


def page[T](
    rows: Sequence[T] | QuerySet[Any], wanted: Paged, show: Callable[[list[T]], Iterable[Facts]]
) -> Facts:
    """One page of rows, with where to go on."""
    total = rows.count() if isinstance(rows, QuerySet) else len(rows)
    end = wanted.offset + wanted.limit
    answer: Facts = {"total": total, "rows": list(show(list(rows[wanted.offset : end])))}
    if end < total:
        answer["next_offset"] = end
    return answer


# --- Tools -----------------------------------------------------------------


class UnknownTool(Exception):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    arguments: type[Arguments]
    run: Callable[[User, Any], Facts]
    needs: tuple[Privilege, ...]
    either: tuple[Privilege, ...]  # one of these is enough, besides what it needs

    def open_to(self, user: User) -> bool:
        return all(map(user.may, self.needs)) and (
            not self.either or any(map(user.may, self.either))
        )


tools: dict[str, Tool] = {}


def tool[A: Arguments](
    title: str, *needs: Privilege, either: tuple[Privilege, ...] = ()
) -> Callable[[Callable[[User, A], Facts]], Callable[[User, A], Facts]]:
    def add(function: Callable[[User, A], Facts]) -> Callable[[User, A], Facts]:
        _, wanted = inspect.signature(function).parameters.values()
        name = function.__name__
        tools[name] = Tool(
            name=name,
            title=title,
            description=inspect.cleandoc(function.__doc__ or ""),
            arguments=wanted.annotation,
            run=function,
            needs=needs,
            either=either,
        )
        return function

    return add


def _schema(arguments: type[Arguments]) -> Facts:
    """Without references, which not every client follows, and without repeating the names."""
    schema = arguments.model_json_schema()
    definitions = schema.pop("$defs", {})

    def simple(value: Any, *, names: bool = False) -> Any:
        if isinstance(value, list):
            return [simple(one) for one in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            value = definitions[value["$ref"].rsplit("/", 1)[1]]
        return {
            key: simple(one, names=key == "properties")
            for key, one in value.items()
            if names or key != "title"
        }

    found: Facts = simple(schema)
    return found


def describe(user: User) -> list[Facts]:
    """The tools that this connection can use."""
    return [
        {
            "name": one.name,
            "title": one.title,
            "description": one.description,
            "inputSchema": _schema(one.arguments),
            "annotations": {"readOnlyHint": True, "openWorldHint": False},
        }
        for one in tools.values()
        if one.open_to(user)
    ]


def call(user: User, name: Any, arguments: Any) -> Facts:
    """Raises an error whose message helps the AI model to correct its request."""
    found = tools.get(name) if isinstance(name, str) else None
    if found is None:
        raise UnknownTool
    if not found.open_to(user):
        missing = [privilege for privilege in found.needs if not user.may(privilege)]
        wanted, word = (missing, "and") if missing else (found.either, "or")
        labels = f" {word} ".join(f"“{privilege.label}”" for privilege in wanted)
        raise Denied(f"This connection needs the privilege {labels}.")
    return found.run(user, _read(found.arguments, arguments))


def _read(kind: type[Arguments], arguments: Any) -> Arguments:
    if not isinstance(arguments, dict):
        raise Invalid("The arguments must be an object.")
    given = {name: value for name, value in arguments.items() if value is not None}
    try:
        # From JSON, because the strict rules then still accept the values of an enum.
        return kind.model_validate_json(json.dumps(given))
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, one['loc']))}: {one['msg']}."
            for one in error.errors(include_url=False)
        ]
        raise Invalid(" ".join(problems)[:1000]) from None
