# notion-guard-mcp

An MCP server that lets an AI agent read a Notion workspace and **propose** changes to it. Nothing is written until a person approves the proposal from a separate command line tool.

Built for teams that keep real operational data in Notion (tasks, clients, month end checklists) and want an agent to help without handing it the keys.

## Why

Most Notion integrations for agents expose "update page" as a tool. That is fine for a personal workspace and risky for a shared one: one wrong tool call changes a client record and nobody knows why.

This server separates the two halves of a write:

1. The agent **proposes**: which page, which properties, old value, new value, and a reason.
2. A person **approves or rejects** in a terminal. The agent has no tool for this step.
3. Only then can the agent **apply**, and the server checks the conditions again.

## What the server refuses

| Situation | Result |
| --- | --- |
| The proposal was not approved | Refused, and the attempt is logged |
| The database is not on the allowlist | Refused, even with an approval |
| The approval is older than the TTL (24 hours by default) | Refused |
| Someone edited the page after the proposal was created | Refused, because the approved diff is stale |
| The property is a formula, rollup, relation, person or file | Refused before a proposal exists |
| The new value equals the current one | Refused, nothing to approve |
| No reason, or a reason under 10 characters | Refused |

Each row is a test in `tests/test_guard.py`.

## Tools

| Tool | What it does |
| --- | --- |
| `search` | Find pages and databases by title |
| `describe_database` | Property names, types, select options, and whether the agent may propose changes |
| `query_database` | Rows with plain values instead of Notion's nested property objects |
| `get_page` | Properties and text content of one page |
| `propose_update` | Create a proposal to change properties of a page |
| `propose_create` | Create a proposal for a new page in a database |
| `proposal_status` | pending, approved, rejected, applied or expired |
| `apply_proposal` | Write an approved proposal to Notion |

There is no approve tool on purpose. Approval lives in the CLI, which reads the same SQLite file as the server:

```
notion-guard list
notion-guard show prop_65a8dc3f
notion-guard approve prop_65a8dc3f
notion-guard reject prop_65a8dc3f
notion-guard audit
```

Example of `notion-guard audit` after one change:

```
2026-12-28T17:14:09  prop_65a8dc3f  proposed       agent  Statement reconciled, closing
2026-12-28T17:14:09  prop_65a8dc3f  apply_refused  agent  this proposal is waiting for a person to approve it
2026-12-28T17:14:09  prop_65a8dc3f  approved       ana
2026-12-28T17:14:09  prop_65a8dc3f  applied        agent  page p1
```

## Setup

1. Create an internal integration at https://www.notion.so/profile/integrations and copy its token.
2. In Notion, open each database the agent should see and add the integration under Connections.
3. Install and configure:

```
pip install -e .
cp .env.example .env
notion-guard check
```

`notion-guard check` only reads: it prints the properties and the first rows of each writable database, so you can confirm the token and the connection before an agent uses the server. The `.env` file in the working directory is loaded on start; real environment variables take precedence.

| Variable | Meaning |
| --- | --- |
| `NOTION_TOKEN` | Token of the integration |
| `NOTION_GUARD_WRITABLE` | Comma separated database IDs the agent may propose changes to. Empty means read only |
| `NOTION_GUARD_DB` | Path of the SQLite file with proposals and the audit log |
| `NOTION_GUARD_TTL_HOURS` | Hours before a proposal expires. Default 24 |

4. Register the server in an MCP client, for example Claude Desktop:

```json
{
  "mcpServers": {
    "notion-guard": {
      "command": "notion-guard-mcp",
      "env": {
        "NOTION_TOKEN": "secret_xxx",
        "NOTION_GUARD_WRITABLE": "your-database-id",
        "NOTION_GUARD_DB": "/absolute/path/notion_guard.db"
      }
    }
  }
}
```

## How it is organized

| File | Responsibility |
| --- | --- |
| `notion.py` | Thin HTTP client with pagination and rate limit retries. The only file that knows the Notion API |
| `simplify.py` | Notion property objects to plain values and back |
| `store.py` | SQLite: proposals, decisions and an append only audit log |
| `service.py` | The rules. No MCP and no HTTP in here, so it is easy to test |
| `server.py` | MCP tools, each a thin wrapper over the service |
| `cli.py` | The approver's tool |

## Tests

```
pip install -e ".[dev]"
pytest
ruff check .
```

The rules are tested against an in-memory fake of the Notion API (`tests/fake_notion.py`) and the HTTP client against a mock transport, so the suite needs no token and runs in CI.

## Limits

- Writes cover property values only: title, text, number, select, status, multi select, date, checkbox, url, email and phone. Page content (blocks) is read only.
- Approval is local: whoever can run the CLI on the machine with the SQLite file can approve. A shared deployment would need real identities.
- It uses Notion API version `2022-06-28`. Workspaces that rely on multi source databases need the newer data source endpoints.
- The automated tests use a fake backend. Run it against a test workspace before trusting it with real data.

## How this was built

Built with AI assisted development (Claude). I reviewed the design and the safety rules, and ran the test suite and the server myself before publishing.

## License

MIT
