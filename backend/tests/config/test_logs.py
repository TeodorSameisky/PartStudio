import json
import logging
import logging.config

import pytest

from partstudio.config.logs import JsonFormatter, RequestIdFilter, logging_settings
from partstudio.core.context import request_id
from partstudio.core.keys import new_key


def line(**extra):
    record = logging.LogRecord("partstudio", logging.INFO, "x.py", 1, "%s parts", (3,), None)
    vars(record).update(extra)
    token = request_id.set("abc12345")
    try:
        RequestIdFilter().filter(record)
    finally:
        request_id.reset(token)
    return json.loads(JsonFormatter().format(record))


def test_a_line_is_one_json_object():
    entry = line(status=200, user="")
    assert (entry["message"], entry["level"], entry["status"]) == ("3 parts", "INFO", 200)
    assert entry["request_id"] == "abc12345" and "user" not in entry
    assert entry["at"].endswith("+00:00")


@pytest.mark.parametrize("style", ["json", "text"])
def test_no_line_shows_a_key(style):
    """KiCad can send its key only in the address, and Django writes addresses into its errors."""
    settings = logging_settings(style, "INFO")["formatters"][style]
    formatter = logging.config.DictConfigurator({}).configure_formatter(settings)
    key = new_key()
    path = f"/kicad/{key}/x"
    record = logging.LogRecord("django", logging.ERROR, "x.py", 1, "Error: %s", (path,), None)
    record.path = path
    written = formatter.format(record)
    assert key not in written and "/ps_.../x" in written
