"""MCP entry point. Each tool is a thin wrapper over `Service`."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from mcp.server.mcpserver import MCPServer

from .config import Settings, load_env_file
from .notion import NotionClient, NotionError
from .service import GuardError, Service
from .store import Store

INSTRUCTIONS = """\
Read tools query Notion directly. You cannot write to Notion directly.
To change or create a page, call propose_update or propose_create with a clear
reason. That returns a proposal a person must approve outside this
conversation. Tell the user the proposal ID and what it changes, then stop.
Call apply_proposal only after the user says it was approved. Never ask the
user for a token and never retry a refused apply without a new approval.
"""

mcp = MCPServer("notion-guard", instructions=INSTRUCTIONS)


@lru_cache(maxsize=1)
def service() -> Service:
    load_env_file()
    settings = Settings.from_env()
    notion = NotionClient(settings.token, settings.notion_version)
    return Service(notion, Store(settings.db_path, settings.ttl_hours), settings)


def _run(call) -> Any:
    """Turn refusals and API errors into a result the model can read."""
    try:
        return call()
    except GuardError as error:
        return {"refused": str(error)}
    except NotionError as error:
        return {"error": str(error)}


@mcp.tool()
def search(query: str, limit: int = 10) -> Any:
    """Find pages and databases by title. Returns id, title and url."""
    return _run(lambda: service().search(query, limit))


@mcp.tool()
def describe_database(database_id: str) -> Any:
    """Property names, types and select options of a database, and whether the agent may
    propose changes to it. Call this before filtering or proposing changes."""
    return _run(lambda: service().describe_database(database_id))


@mcp.tool()
def query_database(database_id: str, filter: dict | None = None, limit: int = 25) -> Any:
    """Rows of a database with plain property values. `filter` is a Notion filter object,
    for example {"property": "Status", "status": {"equals": "Open"}}. Max 100 rows."""
    return _run(lambda: service().query_database(database_id, filter, limit))


@mcp.tool()
def get_page(page_id: str, include_content: bool = True) -> Any:
    """One page: its properties and, optionally, its text content."""
    return _run(lambda: service().get_page(page_id, include_content))


@mcp.tool()
def propose_update(page_id: str, changes: dict, reason: str) -> Any:
    """Propose new values for properties of a page. `changes` maps property name to the
    new plain value. Nothing is written: a person has to approve the proposal first."""
    return _run(lambda: service().propose_update(page_id, changes, reason))


@mcp.tool()
def propose_create(database_id: str, properties: dict, reason: str) -> Any:
    """Propose a new page in a database. Nothing is written until a person approves."""
    return _run(lambda: service().propose_create(database_id, properties, reason))


@mcp.tool()
def proposal_status(proposal_id: str) -> Any:
    """Current status of a proposal: pending, approved, rejected, applied or expired."""
    return _run(lambda: service().proposal_status(proposal_id))


@mcp.tool()
def apply_proposal(proposal_id: str) -> Any:
    """Write an approved proposal to Notion. Refused if it is not approved, expired, or if
    the page changed since the proposal was created."""
    return _run(lambda: service().apply(proposal_id))


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
