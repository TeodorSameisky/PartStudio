"""The client that other programs use must understand the endpoint, not only our tests."""

import asyncio
from collections.abc import Coroutine
from concurrent.futures import Future, ThreadPoolExecutor
from queue import Queue
from typing import Any

import httpx2
import pytest
from mcp.client import Client as McpClient
from mcp.client.streamable_http import streamable_http_client

from tests.oauth_client import MCP, connect


class ToDjango(httpx2.AsyncBaseTransport):
    """Hands the requests of the client to Django's test client instead of a network.

    The client runs in a second thread, because only the thread of the test sees its data.
    """

    def __init__(self, client: Any) -> None:
        self.client = client
        self.waiting = Queue[tuple[httpx2.Request, bytes, Future[httpx2.Response]] | None]()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        answer = Future[httpx2.Response]()
        self.waiting.put((request, await request.aread(), answer))
        return await asyncio.wrap_future(answer)

    def serve(self, talk: Coroutine[Any, Any, None]) -> None:
        with ThreadPoolExecutor(1) as pool:
            finished = pool.submit(asyncio.run, talk)
            finished.add_done_callback(lambda _: self.waiting.put(None))
            while entry := self.waiting.get():
                request, body, answer = entry
                try:
                    answer.set_result(self._ask(request, body))
                except Exception as error:
                    answer.set_exception(error)
            finished.result()

    def _ask(self, request: httpx2.Request, body: bytes) -> httpx2.Response:
        kind = request.headers.get("Content-Type", "")
        found = self.client.generic(
            request.method, request.url.path, body, kind, headers=dict(request.headers)
        )
        return httpx2.Response(
            found.status_code, headers=dict(found.headers), content=found.content
        )


@pytest.mark.parametrize(("mode", "version"), [("auto", "2026-07-28"), ("legacy", "2025-11-25")])
def test_the_official_client(ada, client, drives, mode, version) -> None:
    token = connect(client, ada)["access_token"]
    network = ToDjango(client)

    async def talk() -> None:
        headers = {"Authorization": f"Bearer {token}"}
        http = httpx2.AsyncClient(transport=network, headers=headers)
        async with http, McpClient(streamable_http_client(MCP, http_client=http), mode=mode) as ai:
            assert ai.protocol_version == version
            assert ai.instructions and "PartStudio" in ai.instructions
            listed = (await ai.list_tools()).tools
            assert "get_part" in [tool.name for tool in listed]
            result = await ai.call_tool("get_part", {"kpn": "1301-001"})
            assert not result.is_error and result.structured_content
            assert result.structured_content["description"] == "Header 4 pins"
            wrong = await ai.call_tool("get_part", {"kpn": "9-9"})
            assert wrong.is_error and "There is no part 9-9" in str(wrong.content)

    network.serve(talk())
