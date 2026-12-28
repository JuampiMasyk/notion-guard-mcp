"""The rules of the server, independent of MCP and of the real Notion API.

Reads go straight to Notion. Writes never do: the agent can only create a
proposal, and `apply` runs it only when all of these hold:

1. the database is on the allowlist (checked again at apply time),
2. a person approved the proposal through the CLI,
3. the proposal has not expired,
4. the page was not edited after the proposal was created.
"""

from __future__ import annotations

from typing import Any

from .config import Settings
from .notion import NotionAPI
from .simplify import (
    UnsupportedProperty,
    block_text,
    page_title,
    read_properties,
    simplify_page,
    write_property,
)
from .store import Store


class GuardError(Exception):
    """A request the guard refuses. The message is safe to show to the agent."""


class Service:
    def __init__(self, notion: NotionAPI, store: Store, settings: Settings):
        self.notion = notion
        self.store = store
        self.settings = settings

    # Reads

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        results = self.notion.search(query, _clamp(limit))
        out = []
        for item in results:
            if item.get("object") == "page":
                out.append({"type": "page", "id": item["id"], "title": page_title(item),
                            "url": item.get("url")})
            elif item.get("object") == "database":
                title = "".join(t.get("plain_text", "") for t in item.get("title", []))
                out.append({"type": "database", "id": item["id"], "title": title,
                            "url": item.get("url")})
        return out

    def describe_database(self, database_id: str) -> dict[str, Any]:
        database = self.notion.get_database(database_id)
        properties = {}
        for name, prop in database.get("properties", {}).items():
            kind = prop.get("type")
            entry: dict[str, Any] = {"type": kind}
            if kind in ("select", "status", "multi_select"):
                entry["options"] = [o.get("name") for o in prop.get(kind, {}).get("options", [])]
            properties[name] = entry
        return {
            "id": database.get("id"),
            "title": "".join(t.get("plain_text", "") for t in database.get("title", [])),
            "writable": self.settings.can_write(database.get("id")),
            "properties": properties,
        }

    def query_database(
        self, database_id: str, filter: dict[str, Any] | None = None, limit: int = 25
    ) -> list[dict[str, Any]]:
        pages = self.notion.query_database(database_id, filter, _clamp(limit))
        return [simplify_page(page) for page in pages]

    def get_page(self, page_id: str, include_content: bool = True) -> dict[str, Any]:
        page = simplify_page(self.notion.get_page(page_id))
        if include_content:
            blocks = self.notion.get_blocks(page_id, 100)
            page["content"] = "\n".join(filter(None, (block_text(b) for b in blocks)))
        return page

    # Writes, always through a proposal

    def propose_update(self, page_id: str, changes: dict[str, Any], reason: str) -> dict[str, Any]:
        _require_reason(reason)
        if not changes:
            raise GuardError("no changes given")
        page = self.notion.get_page(page_id)
        database_id = page.get("parent", {}).get("database_id")
        self._require_writable(database_id)
        current = page.get("properties", {})
        current_plain = read_properties(current)
        diff, payload = {}, {}
        for name, new_value in changes.items():
            if name not in current:
                raise GuardError(f"the page has no property named '{name}'")
            if current_plain[name] == new_value:
                continue
            payload[name] = _build(current[name].get("type"), name, new_value)
            diff[name] = {"from": current_plain[name], "to": new_value}
        if not diff:
            raise GuardError("the page already has those values, nothing to change")
        proposal = self.store.create(
            kind="update", database_id=database_id, page_id=page["id"],
            page_title=page_title(page), changes=diff, payload=payload,
            base_edited_time=page.get("last_edited_time"), reason=reason,
        )
        return _public(proposal)

    def propose_create(
        self, database_id: str, properties: dict[str, Any], reason: str
    ) -> dict[str, Any]:
        _require_reason(reason)
        self._require_writable(database_id)
        schema = self.notion.get_database(database_id).get("properties", {})
        title_name = next((n for n, p in schema.items() if p.get("type") == "title"), None)
        if title_name is None or not properties.get(title_name):
            raise GuardError(f"a new page needs a value for the title property '{title_name}'")
        diff, payload = {}, {}
        for name, value in properties.items():
            if name not in schema:
                raise GuardError(f"the database has no property named '{name}'")
            payload[name] = _build(schema[name].get("type"), name, value)
            diff[name] = {"from": None, "to": value}
        proposal = self.store.create(
            kind="create", database_id=database_id, page_id=None,
            page_title=str(properties[title_name]), changes=diff, payload=payload,
            base_edited_time=None, reason=reason,
        )
        return _public(proposal)

    def proposal_status(self, proposal_id: str) -> dict[str, Any]:
        proposal = self.store.get(proposal_id)
        if proposal is None:
            raise GuardError(f"unknown proposal '{proposal_id}'")
        return _public(proposal)

    def apply(self, proposal_id: str) -> dict[str, Any]:
        proposal = self.store.get(proposal_id)
        if proposal is None:
            raise GuardError(f"unknown proposal '{proposal_id}'")
        try:
            self._check_applicable(proposal)
        except GuardError as error:
            self.store.record_refusal(proposal_id, str(error))
            raise
        if proposal["kind"] == "update":
            result = self.notion.update_page(proposal["page_id"], proposal["payload"])
        else:
            result = self.notion.create_page(proposal["database_id"], proposal["payload"])
        self.store.mark_applied(proposal_id, f"page {result.get('id')}")
        return {"proposal": proposal_id, "status": "applied", "page_id": result.get("id"),
                "url": result.get("url")}

    def _check_applicable(self, proposal: dict[str, Any]) -> None:
        status = proposal["status"]
        if status == "pending":
            raise GuardError(
                "this proposal is waiting for a person to approve it. "
                f"Ask them to run: notion-guard approve {proposal['id']}"
            )
        if status != "approved":
            raise GuardError(f"this proposal is {status} and cannot be applied")
        self._require_writable(proposal["database_id"])
        if proposal["kind"] == "update":
            page = self.notion.get_page(proposal["page_id"])
            if page.get("last_edited_time") != proposal["base_edited_time"]:
                raise GuardError(
                    "the page was edited after this proposal was created, so the approved "
                    "diff may no longer be accurate. Create a new proposal."
                )

    def _require_writable(self, database_id: str | None) -> None:
        if not self.settings.can_write(database_id):
            raise GuardError(
                "this database is read only for the agent. A person can allow writes by "
                "adding its ID to NOTION_GUARD_WRITABLE."
            )


def _clamp(limit: int) -> int:
    return max(1, min(int(limit), 100))


def _require_reason(reason: str) -> None:
    if not reason or len(reason.strip()) < 10:
        raise GuardError("give a reason of at least 10 characters, the approver will read it")


def _build(kind: str | None, name: str, value: Any) -> dict[str, Any]:
    try:
        return write_property(kind or "", value)
    except UnsupportedProperty as error:
        raise GuardError(f"property '{name}': {error}") from error


def _public(proposal: dict[str, Any]) -> dict[str, Any]:
    """What the agent sees. The raw Notion payload stays in the store."""
    keys = ("id", "kind", "status", "page_title", "page_id", "database_id", "changes", "reason",
            "expires_at", "decided_by")
    out = {key: proposal[key] for key in keys}
    if proposal["status"] == "pending":
        out["next_step"] = f"a person must run: notion-guard approve {proposal['id']}"
    return out
