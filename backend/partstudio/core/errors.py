"""The errors that rules raise. Their messages are written for the person who uses PartStudio.

Rules know nothing of HTTP. The interfaces translate these errors, see interfaces/api/errors.py.
"""

from collections.abc import Iterable, Mapping
from typing import Any, NoReturn

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError


class DomainError(Exception):
    """Something is not possible, for a reason that the person can understand."""

    code = "error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class Denied(DomainError):
    """This person may not do that."""

    code = "denied"


class Missing(DomainError):
    """The item does not exist, or this person may not know that it does."""

    code = "missing"


class Conflict(DomainError):
    """The item is not in a state in which this is possible."""

    code = "conflict"


class Outdated(Conflict):
    """Somebody else changed the item since this person opened it."""

    code = "outdated"

    def __init__(self) -> None:
        super().__init__(
            "Someone changed this in the meantime. Check the current content and try again."
        )


class Unavailable(DomainError):
    """Another service, such as a distributor, does not answer."""

    code = "unavailable"


class NeedsConfirmation(Conflict):
    """Probably a mistake, but the person may insist. `details` helps to choose."""

    code = "needs_confirmation"

    def __init__(self, doubts: Iterable[str], details: Mapping[str, Any] | None = None) -> None:
        self.doubts = list(doubts)
        self.details = dict(details or {})
        super().__init__(" ".join(self.doubts))


class Invalid(DomainError):
    """The input is wrong: the whole of it, single fields, or rows of a file."""

    code = "invalid"

    def __init__(
        self,
        message: str = "",
        *,
        fields: Mapping[str, str | Iterable[str]] | None = None,
        rows: Iterable[str] = (),
    ) -> None:
        self.fields = {
            name: [texts] if isinstance(texts, str) else list(texts)
            for name, texts in (fields or {}).items()
        }
        self.rows = list(rows)
        first = next((texts[0] for texts in self.fields.values() if texts), "")
        super().__init__(message or first or next(iter(self.rows), "This is not valid."))

    @classmethod
    def from_model(cls, error: ValidationError) -> "Invalid":
        """From the checks of a Django model."""
        if not hasattr(error, "error_dict"):
            return cls(" ".join(error.messages))
        fields = dict(error.message_dict)
        general = fields.pop(NON_FIELD_ERRORS, [])
        return cls(" ".join(general), fields=fields)


def need_reason(text: str, message: str = "Say why you change this.") -> str:
    """The reason without spaces around it. Many changes are only allowed with one."""
    text = text.strip()
    if not text:
        raise Invalid(fields={"reason": message})
    return text


def never(message: str) -> NoReturn:
    """For states that the rules rule out."""
    raise AssertionError(message)
