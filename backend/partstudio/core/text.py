"""Small helpers for text and numbers that people read."""

import re
from collections.abc import Iterable
from decimal import Decimal

from django.db.models import Func


def match_key(text: str) -> str:
    """Letters and digits only, so spelling variants of a name or number are found."""
    return "".join(c for c in text.casefold() if c.isalnum())


def one_line(text: str) -> str:
    return " ".join(text.split())


def plain(number: Decimal) -> str:
    """Without an exponent and without zeros at the end: 10, 0.5"""
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def natural_key(text: str) -> list[tuple[bool, int | str]]:
    """Sorts R2 before R10."""
    return [
        (not piece.isdigit(), int(piece) if piece.isdigit() else piece)
        for piece in re.findall(r"[0-9]+|[^0-9]+", text)
    ]


def in_natural_order(texts: Iterable[str]) -> list[str]:
    return sorted(texts, key=natural_key)


class NaturalOrder(Func):
    """The same order in the database: a text in which every number has at least ten digits."""

    template = (
        "regexp_replace(regexp_replace(lower(%(expressions)s), "
        r"'([0-9]+)', '000000000\1', 'g'), '0*([0-9]{10,})', '\1', 'g')"
    )


def split_references(text: str) -> list[str]:
    """R1, R2 R3 becomes three references."""
    return [item for item in re.split(r"[\s,;]+", text) if item]
