"""Read settings from environment variables, with clear errors."""

import os

from django.core.exceptions import ImproperlyConfigured

_REQUIRED = object()


def text(name, default=_REQUIRED):
    value = os.environ.get(name, "").strip()
    if value:
        return value
    if default is _REQUIRED:
        raise ImproperlyConfigured(f"Environment variable {name} is required.")
    return default


def number(name, default):
    """A whole number above zero."""
    value = text(name, str(default))
    if not (value.isascii() and value.isdigit() and 0 < int(value) < 1_000):
        raise ImproperlyConfigured(f"Environment variable {name} must be a number from 1 to 999.")
    return int(value)


def flag(name, default=False):
    value = text(name, "").lower()
    if not value:
        return default
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ImproperlyConfigured(f"Environment variable {name} must be true or false.")
