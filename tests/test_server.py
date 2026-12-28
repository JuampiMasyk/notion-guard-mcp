"""The MCP layer exposes the expected tools and no way to approve."""

import asyncio

from notion_guard import server


def test_tools_exposed():
    tools = asyncio.run(server.mcp.list_tools())
    names = {tool.name for tool in tools}
    assert names == {"search", "describe_database", "query_database", "get_page",
                     "propose_update", "propose_create", "proposal_status", "apply_proposal"}
    assert not any("approve" in name or "reject" in name for name in names)


def test_refusals_become_results_not_exceptions():
    from notion_guard.service import GuardError

    def refuse():
        raise GuardError("no")

    assert server._run(refuse) == {"refused": "no"}
