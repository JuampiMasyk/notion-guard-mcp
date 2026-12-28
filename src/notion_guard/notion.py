"""Thin client for the parts of the Notion API this server uses.

The rest of the code depends on the small `NotionAPI` interface, so tests run
against an in-memory fake and never touch the network.
"""

from __future__ import annotations

import time
from typing import Any, Protocol

import httpx

BASE_URL = "https://api.notion.com/v1"
MAX_RETRIES = 3


class NotionError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"Notion API error {status}: {message}")
        self.status = status


class NotionAPI(Protocol):
    def search(self, query: str, limit: int) -> list[dict[str, Any]]: ...
    def get_database(self, database_id: str) -> dict[str, Any]: ...
    def query_database(
        self, database_id: str, filter: dict[str, Any] | None, limit: int
    ) -> list[dict[str, Any]]: ...
    def get_page(self, page_id: str) -> dict[str, Any]: ...
    def get_blocks(self, block_id: str, limit: int) -> list[dict[str, Any]]: ...
    def update_page(self, page_id: str, properties: dict[str, Any]) -> dict[str, Any]: ...
    def create_page(self, database_id: str, properties: dict[str, Any]) -> dict[str, Any]: ...


class NotionClient:
    def __init__(
        self,
        token: str,
        version: str = "2022-06-28",
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ):
        if not token:
            raise ValueError("NOTION_TOKEN is not set")
        self._sleep = sleep
        self._http = httpx.Client(
            base_url=BASE_URL,
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Notion-Version": version,
                "Content-Type": "application/json",
            },
        )

    def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> dict:
        for attempt in range(MAX_RETRIES + 1):
            response = self._http.request(method, path, json=json)
            if response.status_code != 429 or attempt == MAX_RETRIES:
                break
            # Notion rate limits at about 3 requests per second and says how long to wait.
            self._sleep(min(float(response.headers.get("Retry-After", "1")), 10.0))
        if response.status_code >= 400:
            try:
                message = response.json().get("message", response.text)
            except ValueError:
                message = response.text
            raise NotionError(response.status_code, message)
        return response.json()

    def _paginate(self, method: str, path: str, body: dict[str, Any], limit: int) -> list[dict]:
        """Follow `next_cursor` until `limit` results are collected."""
        results: list[dict] = []
        cursor: str | None = None
        while len(results) < limit:
            page_size = min(100, limit - len(results))
            if method == "GET":
                query = f"?page_size={page_size}" + (f"&start_cursor={cursor}" if cursor else "")
                data = self._request("GET", path + query)
            else:
                payload = {**body, "page_size": page_size}
                if cursor:
                    payload["start_cursor"] = cursor
                data = self._request("POST", path, payload)
            results.extend(data.get("results", []))
            cursor = data.get("next_cursor")
            if not data.get("has_more") or not cursor:
                break
        return results[:limit]

    def search(self, query: str, limit: int) -> list[dict]:
        return self._paginate("POST", "/search", {"query": query}, limit)

    def get_database(self, database_id: str) -> dict:
        return self._request("GET", f"/databases/{database_id}")

    def query_database(self, database_id: str, filter: dict | None, limit: int) -> list[dict]:
        body = {"filter": filter} if filter else {}
        return self._paginate("POST", f"/databases/{database_id}/query", body, limit)

    def get_page(self, page_id: str) -> dict:
        return self._request("GET", f"/pages/{page_id}")

    def get_blocks(self, block_id: str, limit: int) -> list[dict]:
        return self._paginate("GET", f"/blocks/{block_id}/children", {}, limit)

    def update_page(self, page_id: str, properties: dict) -> dict:
        return self._request("PATCH", f"/pages/{page_id}", {"properties": properties})

    def create_page(self, database_id: str, properties: dict) -> dict:
        body = {"parent": {"database_id": database_id}, "properties": properties}
        return self._request("POST", "/pages", body)
