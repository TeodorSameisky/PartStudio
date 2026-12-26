"""The list of tools, their arguments, and one way to call them.

A tool is a function with the decorator `tool`. It gets the person, limited to what the
connection may do, and its arguments as a model. Its docstring is what the AI model reads.

Most tools read. The others prepare something for a person: a draft, or a proposal that waits
for its approval. No tool sends, approves or releases anything, and none changes what is valid.
"""

import inspect
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import Annotated, Any

from django.db import transaction
from django.db.models import QuerySet
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from partstudio.core.errors import Denied, DomainError, Invalid, NeedsConfirmation
from partstudio.platform.identity.models import User
from partstudio.platform.identity.privileges import Privilege

type Facts = dict[str, Any]

MOST_ROWS = 200
MOST_PROBLEMS = 50  # in one answer; whoever corrects them asks again

# --- Arguments -------------------------------------------------------------


def _storable(text: str) -> str:
    if "\0" in text:
        raise ValueError("This text contains a character that cannot be used")
    return text


Text = Annotated[str, Field(max_length=200), AfterValidator(_storable)]
Reason = Annotated[str, Field(max_length=300), AfterValidator(_storable)]
WebAddress = Annotated[str, Field(max_length=500), AfterValidator(_storable)]
Notes = Annotated[str, Field(max_length=10_000), AfterValidator(_storable)]
FileText = Annotated[str, Field(max_length=4_000_000), AfterValidator(_storable)]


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


class Effect(Enum):
    """What a tool does. Clients use it to decide when they ask the person first."""

    READS = auto()
    ASKS_OTHERS = auto()  # reads too, but from other companies
    ADDS = auto()  # a draft or a proposal
    CHANGES = auto()  # what is in a draft

    @property
    def writes(self) -> bool:
        return self in (Effect.ADDS, Effect.CHANGES)


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    arguments: type[Arguments]
    run: Callable[[User, Any], Facts]
    needs: tuple[Privilege, ...]
    either: tuple[Privilege, ...]  # one of these is enough, besides what it needs
    effect: Effect

    @property
    def hints(self) -> dict[str, bool]:
        return {
            "readOnlyHint": not self.effect.writes,
            "destructiveHint": self.effect == Effect.CHANGES,
            "openWorldHint": self.effect == Effect.ASKS_OTHERS,
        }

    def open_to(self, user: User) -> bool:
        return all(map(user.may, self.needs)) and (
            not self.either or any(map(user.may, self.either))
        )


tools: dict[str, Tool] = {}


def tool[A: Arguments](
    title: str,
    *needs: Privilege,
    either: tuple[Privilege, ...] = (),
    effect: Effect = Effect.READS,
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
            effect=effect,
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
            # What the argument says itself, such as its default, stands beside the reference.
            own = {key: one for key, one in value.items() if key != "$ref"}
            value = definitions[value["$ref"].rsplit("/", 1)[1]] | own
        return {
            key: simple(one, names=key == "properties")
            for key, one in value.items()
            if names or key != "title"
        }

    found: Facts = simple(schema)
    return found


def describe(user: User) -> list[Facts]:
    """The tools that this connection can use, first those that only read."""
    return [
        {
            "name": one.name,
            "title": one.title,
            "description": one.description,
            "inputSchema": _schema(one.arguments),
            "annotations": one.hints,
        }
        for one in sorted(tools.values(), key=lambda one: one.effect.writes)
        if one.open_to(user)
    ]


def can_write(user: User) -> bool:
    return any(one.effect.writes and one.open_to(user) for one in tools.values())


def call(user: User, name: Any, arguments: Any) -> Facts:
    """Raises an error that `explain` puts into words for the AI model."""
    found = tools.get(name) if isinstance(name, str) else None
    if found is None:
        raise UnknownTool
    if not found.open_to(user):
        missing = [privilege for privilege in found.needs if not user.may(privilege)]
        wanted, word = (missing, "and") if missing else (found.either, "or")
        labels = f" {word} ".join(f"“{privilege.label}”" for privilege in wanted)
        raise Denied(f"This connection needs the privilege {labels}.")
    given = _read(found.arguments, arguments)
    if not found.effect.writes:
        return found.run(user, given)
    with transaction.atomic():  # all of it or nothing, also if the tool takes several steps
        return found.run(user, given)


def explain(error: DomainError) -> str:
    """Everything that is wrong, so that the AI model can correct its request at once."""
    lines = [error.message]
    if isinstance(error, NeedsConfirmation):
        lines.append(
            "Ask the user, unless they have already answered this. "
            "If they are sure, call this again with confirmed: true."
        )
    if isinstance(error, Invalid):
        found = [f"{name}: {text}" for name, texts in error.fields.items() for text in texts]
        found += error.rows
        first = [text for texts in error.fields.values() for text in texts] + error.rows
        # The message is often only the first of them.
        lines = found if error.message in first else [error.message, *found]
    if len(lines) > MOST_PROBLEMS:
        lines = [*lines[:MOST_PROBLEMS], f"And {len(lines) - MOST_PROBLEMS} more problems."]
    return "\n".join(lines)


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
        text = " ".join(problems)[:1000]
        if not given.keys() <= kind.model_fields.keys():
            text += f" This tool takes: {', '.join(kind.model_fields)}."
        raise Invalid(text) from None
