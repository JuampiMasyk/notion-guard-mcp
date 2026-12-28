"""In-memory stand-in for the Notion API, shaped like the real responses."""

from __future__ import annotations

import copy
from typing import Any

DB_TASKS = "11111111-1111-1111-1111-111111111111"
DB_CLIENTS = "22222222-2222-2222-2222-222222222222"


def _same_id(a: str, b: str) -> bool:
    return a.replace("-", "").lower() == b.replace("-", "").lower()


def _rich(text: str) -> list[dict[str, Any]]:
    return [{"type": "text", "plain_text": text, "text": {"content": text}}]


def _task(page_id: str, name: str, status: str, hours: float | None, due: str | None, done: bool):
    return {
        "object": "page",
        "id": page_id,
        "url": f"https://notion.so/{page_id}",
        "last_edited_time": "2026-12-01T10:00:00.000Z",
        "parent": {"type": "database_id", "database_id": DB_TASKS},
        "properties": {
            "Name": {"type": "title", "title": _rich(name)},
            "Status": {"type": "status", "status": {"name": status}},
            "Hours": {"type": "number", "number": hours},
            "Due": {"type": "date", "date": {"start": due, "end": None} if due else None},
            "Done": {"type": "checkbox", "checkbox": done},
            "Tags": {"type": "multi_select", "multi_select": [{"name": "close"}]},
            "Total": {"type": "formula", "formula": {"type": "number", "number": 42}},
        },
    }


class FakeNotion:
    def __init__(self):
        self.databases = {
            DB_TASKS: {
                "object": "database",
                "id": DB_TASKS,
                "title": _rich("Month end tasks"),
                "properties": {
                    "Name": {"type": "title", "title": {}},
                    "Status": {"type": "status", "status": {"options": [
                        {"name": "Open"}, {"name": "In review"}, {"name": "Closed"}]}},
                    "Hours": {"type": "number", "number": {}},
                    "Due": {"type": "date", "date": {}},
                    "Done": {"type": "checkbox", "checkbox": {}},
                    "Tags": {"type": "multi_select", "multi_select": {"options": []}},
                    "Total": {"type": "formula", "formula": {}},
                },
            },
            DB_CLIENTS: {
                "object": "database",
                "id": DB_CLIENTS,
                "title": _rich("Clients"),
                "properties": {"Name": {"type": "title", "title": {}}},
            },
        }
        self.pages = {
            "p1": _task("p1", "Reconcile bank account", "Open", 3, "2026-12-05", False),
            "p2": _task("p2", "Review vendor invoices", "In review", None, None, False),
            "p3": _task("p3", "Post accruals", "Closed", 1.5, "2026-12-03", True),
        }
        self.pages["c1"] = {
            "object": "page", "id": "c1", "url": "https://notion.so/c1",
            "last_edited_time": "2026-11-20T09:00:00.000Z",
            "parent": {"type": "database_id", "database_id": DB_CLIENTS},
            "properties": {"Name": {"type": "title", "title": _rich("Acme Corp")}},
        }
        self.blocks = {"p1": [
            {"type": "heading_2", "heading_2": {"rich_text": _rich("Steps")}},
            {"type": "to_do", "to_do": {"rich_text": _rich("Download statement"), "checked": True}},
            {"type": "paragraph", "paragraph": {"rich_text": []}},
        ]}
        self.writes: list[tuple[str, str, dict]] = []
        self._next = 100

    def search(self, query: str, limit: int):
        q = query.lower()
        items = list(self.pages.values()) + list(self.databases.values())
        def title(item):
            if item["object"] == "database":
                return item["title"][0]["plain_text"]
            return item["properties"]["Name"]["title"][0]["plain_text"]
        return [copy.deepcopy(i) for i in items if q in title(i).lower()][:limit]

    def get_database(self, database_id: str):
        # Like the real API, accept the ID with or without dashes.
        for known, database in self.databases.items():
            if _same_id(known, database_id):
                return copy.deepcopy(database)
        raise KeyError(database_id)

    def query_database(self, database_id: str, filter, limit: int):
        pages = [p for p in self.pages.values()
                 if _same_id(p["parent"]["database_id"], database_id)]
        if filter and "status" in filter:
            wanted = filter["status"]["equals"]
            pages = [p for p in pages
                     if p["properties"][filter["property"]]["status"]["name"] == wanted]
        return copy.deepcopy(pages[:limit])

    def get_page(self, page_id: str):
        return copy.deepcopy(self.pages[page_id])

    def get_blocks(self, block_id: str, limit: int):
        return copy.deepcopy(self.blocks.get(block_id, []))[:limit]

    def update_page(self, page_id: str, properties: dict):
        self.writes.append(("update", page_id, properties))
        page = self.pages[page_id]
        for name, payload in properties.items():
            kind = page["properties"][name]["type"]
            value = payload[kind]
            if kind in ("title", "rich_text"):
                value = _rich(value[0]["text"]["content"])
            page["properties"][name] = {"type": kind, kind: value}
        page["last_edited_time"] = "2026-12-28T12:00:00.000Z"
        return copy.deepcopy(page)

    def create_page(self, database_id: str, properties: dict):
        self._next += 1
        page_id = f"new{self._next}"
        self.writes.append(("create", page_id, properties))
        self.pages[page_id] = {"object": "page", "id": page_id, "url": f"https://notion.so/{page_id}",
                               "last_edited_time": "2026-12-28T12:00:00.000Z",
                               "parent": {"type": "database_id", "database_id": database_id},
                               "properties": {}}
        return copy.deepcopy(self.pages[page_id])

    def touch(self, page_id: str):
        """Simulate a person editing the page in Notion."""
        self.pages[page_id]["last_edited_time"] = "2026-12-28T15:30:00.000Z"
