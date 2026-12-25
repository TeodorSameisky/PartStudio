import json
import logging

from partstudio.config.logs import JsonFormatter, RequestIdFilter
from partstudio.core.context import request_id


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
