"""Log lines: JSON for servers, plain text for work at the desk.

Both leave out the keys of programs, because some programs send theirs in the address.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from partstudio.core.context import request_id
from partstudio.core.keys import without_keys

_STANDARD = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Values passed as `extra` become fields of their own."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name, value in vars(record).items():
            if name not in _STANDARD and not name.startswith("_") and value not in (None, ""):
                entry[name] = value
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return without_keys(json.dumps(entry, default=str, ensure_ascii=False))


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return without_keys(super().format(record))


def logging_settings(style: str, level: str) -> dict[str, Any]:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {"request_id": {"()": "partstudio.config.logs.RequestIdFilter"}},
        "formatters": {
            "json": {"()": "partstudio.config.logs.JsonFormatter"},
            "text": {
                "()": "partstudio.config.logs.TextFormatter",
                "format": "{asctime} {levelname} {name}: {message}",
                "style": "{",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": style,
                "filters": ["request_id"],
            }
        },
        "root": {"handlers": ["console"], "level": level},
        "loggers": {
            # Django attaches a console handler of its own, which would write lines twice.
            "django": {"handlers": [], "propagate": True},
            "django.server": {"handlers": [], "propagate": True, "level": "WARNING"},
            # Refused requests are in the log of the requests already, with their ID.
            "django.request": {"level": "ERROR"},
            # The Azure library otherwise logs every request.
            "azure": {"level": "WARNING"},
            "procrastinate": {"level": "WARNING"},
        },
    }
