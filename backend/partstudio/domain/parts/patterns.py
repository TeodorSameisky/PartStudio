"""How an organisation writes its part numbers.

A pattern is the text of a number in which {category} stands for the code of the category and
### for the running number with at least so many digits. {category}-### gives 1102-001, and
1102-1000 follows 1102-999.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from partstudio.core.errors import Invalid

CATEGORY = "{category}"
MOST_DIGITS = 8
LARGEST_NUMBER = 10**MOST_DIGITS - 1


def check_pattern(text: str) -> str:
    """The pattern without spaces around it. An empty one means that no numbers are issued."""
    text = text.strip()
    if not text:
        return ""
    digits = re.findall("#+", text)
    problem = ""
    if len(digits) != 1:
        problem = "Write one group of # for the running number, for example ###."
    elif len(digits[0]) > MOST_DIGITS:
        problem = f"Use at most {MOST_DIGITS} digits for the running number."
    elif not re.fullmatch(r"[A-Za-z0-9._#-]*", text.replace(CATEGORY, "", 1)):
        # File names, addresses and every EDA tool can hold these characters.
        problem = f"Besides {CATEGORY} and #, use only letters, digits and the characters - _ ."
    if problem:
        raise Invalid(fields={"pattern": problem})
    return text


def write(pattern: str, code: str, number: int) -> str:
    """The part number for this running number in the category with this code."""
    return re.sub("#+", lambda digits: str(number).zfill(len(digits[0])), pattern).replace(
        CATEGORY, code
    )


@dataclass(frozen=True)
class Numbered:
    code: str  # of the category, empty if the pattern does not contain it
    number: int


@lru_cache
def _shape(pattern: str) -> re.Pattern[str]:
    pieces = re.split(r"(\{category\}|#+)", pattern)
    parts = {CATEGORY: "(?P<code>[0-9]{4})"}
    number = f"(?P<number>[0-9]{{1,{MOST_DIGITS}}})"
    text = "".join(
        number if piece.startswith("#") else parts.get(piece, re.escape(piece)) for piece in pieces
    )
    return re.compile(text, re.IGNORECASE | re.ASCII)


def read(pattern: str, kpn: str) -> Numbered | None:
    """The running number in a part number like this. 1102-1 also contains the number 1."""
    found = _shape(pattern).fullmatch(kpn) if pattern else None
    if found is None:
        return None
    return Numbered(found.groupdict().get("code", ""), int(found["number"]))
