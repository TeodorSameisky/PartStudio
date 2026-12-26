"""For other programs that PartStudio starts. None of them gets to see its secrets."""

import os

_HARMLESS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")


def environment(*more: str) -> dict[str, str]:
    """What such a program may know of our environment. `more` names what it needs besides."""
    return {name: os.environ[name] for name in (*_HARMLESS, *more) if name in os.environ}
