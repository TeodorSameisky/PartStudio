"""What belongs to the request or job that is running."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

# In every log line and error message, so all lines that belong together can be found.
request_id: ContextVar[str] = ContextVar("request_id", default="")

# The AI client that works for a person now. Empty if they use PartStudio themselves.
ai_client: ContextVar[str] = ContextVar("ai_client", default="")


@contextmanager
def working_through(client: str) -> Iterator[None]:
    """Whatever is written inside is marked with the name of this AI client."""
    token = ai_client.set(client)
    try:
        yield
    finally:
        ai_client.reset(token)
