"""Calls the API as one person."""

import json
from typing import Any
from urllib.parse import urlencode

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from partstudio.platform.identity.models import User

FINE = (200, 201, 204)


class Api:
    def __init__(self, user: User | None = None) -> None:
        self.client = Client(raise_request_exception=True)
        if user:
            self.client.force_login(user)

    def call(
        self, method: str, path: str, data: Any = None, *, expect: int = 0, **query: Any
    ) -> Any:
        """The answer as Python objects. It has to work, or to fail with the expected status."""
        response = self.client.generic(
            method,
            f"/api/v1{path}",
            "" if data is None else json.dumps(data, default=str),
            content_type="application/json",
            QUERY_STRING=urlencode(query, doseq=True),
        )
        return self._read(response, expect)

    def _read(self, response: Any, expect: int) -> Any:
        expected = (expect,) if expect else FINE
        text = b"" if response.streaming else response.content
        assert response.status_code in expected, (response.status_code, text[:2000])
        if response.streaming or not text or "json" not in response["Content-Type"]:
            return response
        return response.json()

    def get(self, path: str, *, expect: int = 0, **query: Any) -> Any:
        return self.call("GET", path, expect=expect, **query)

    def post(self, path: str, data: Any = None, *, expect: int = 0, **query: Any) -> Any:
        return self.call("POST", path, data if data is not None else {}, expect=expect, **query)

    def put(self, path: str, data: Any, *, expect: int = 0) -> Any:
        return self.call("PUT", path, data, expect=expect)

    def patch(self, path: str, data: Any, *, expect: int = 0) -> Any:
        return self.call("PATCH", path, data, expect=expect)

    def delete(self, path: str, *, expect: int = 0) -> Any:
        return self.call("DELETE", path, expect=expect)

    def post_form(self, path: str, data: dict[str, Any], *, expect: int = 0) -> Any:
        """For what can have files, such as a comment with images."""
        return self._read(self.client.post(f"/api/v1{path}", data), expect)

    def upload(
        self,
        path: str,
        content: str | bytes,
        *,
        name: str = "bom.csv",
        field: str = "file",
        expect: int = 0,
        **data: Any,
    ) -> Any:
        raw = content.encode() if isinstance(content, str) else content
        form = {**data, field: SimpleUploadedFile(name, raw)}
        return self.post_form(path, form, expect=expect)
