"""Keys for programs. All begin the same, so that people recognise them and logs can hide them."""

import re
import secrets

PREFIX = "ps_"
_KEY = re.compile(rf"{PREFIX}[\w-]{{20,}}")


def new_key() -> str:
    """Only letters, digits, - and _, because some programs send it in the address."""
    return PREFIX + secrets.token_urlsafe(32)


def without_keys(text: str) -> str:
    return _KEY.sub(f"{PREFIX}...", text)
