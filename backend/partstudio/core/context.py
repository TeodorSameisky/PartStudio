"""What belongs to the request or job that is running."""

from contextvars import ContextVar

# In every log line and error message, so all lines that belong together can be found.
request_id: ContextVar[str] = ContextVar("request_id", default="")
