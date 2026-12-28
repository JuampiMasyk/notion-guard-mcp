"""Command line tool for the person who approves changes.

It talks to the same SQLite file as the server and never to the model, so an
agent cannot approve its own proposals through MCP.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from .config import Settings, load_env_file
from .notion import NotionClient, NotionError
from .service import Service
from .store import Store


def _show(proposal: dict) -> str:
    lines = [
        f"{proposal['id']}  [{proposal['status']}]  {proposal['kind']}  {proposal['page_title']}",
        f"  reason:  {proposal['reason']}",
        f"  expires: {proposal['expires_at']}",
    ]
    for name, change in proposal["changes"].items():
        lines.append(f"  {name}: {change['from']!r} -> {change['to']!r}")
    return "\n".join(lines)


def check(service: Service, settings: Settings) -> list[str]:
    """Read each writable database once and describe what the server can see.

    It only reads, so it is safe to run against a real workspace. The token is
    never printed.
    """
    if not settings.token:
        return ["NOTION_TOKEN is not set"]
    if not settings.writable:
        return ["token is set, NOTION_GUARD_WRITABLE is empty: the server is read only"]
    lines = []
    for database_id in sorted(settings.writable):
        info = service.describe_database(database_id)
        lines.append(f"database {info['title']!r} ({database_id}) writable={info['writable']}")
        for name, prop in info["properties"].items():
            lines.append(f"  {name}: {prop['type']}")
        rows = service.query_database(database_id, limit=3)
        lines.append(f"  first rows: {len(rows)}")
        for row in rows:
            lines.append(f"    {row['id']}  {row['title']!r}  {row['properties']}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="notion-guard", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="list proposals")
    listing.add_argument("--status", default="pending")
    for name in ("show", "approve", "reject"):
        sub.add_parser(name, help=f"{name} a proposal").add_argument("proposal_id")
    sub.add_parser("audit", help="show the audit log").add_argument("--limit", type=int, default=30)
    sub.add_parser("check", help="read the writable databases to verify the setup")
    args = parser.parse_args(argv)

    load_env_file()
    settings = Settings.from_env()
    store = Store(settings.db_path, settings.ttl_hours)

    if args.command == "check":
        notion = NotionClient(settings.token, settings.notion_version)
        try:
            print("\n".join(check(Service(notion, store, settings), settings)))
        except NotionError as error:
            print(f"Notion refused the request: {error}", file=sys.stderr)
            return 1
        return 0

    if args.command == "list":
        status = None if args.status == "all" else args.status
        proposals = store.list(status)
        print("\n\n".join(_show(p) for p in proposals) or "no proposals")
        return 0
    if args.command == "audit":
        for row in reversed(store.audit_log(args.limit)):
            print(f"{row['at']}  {row['proposal_id']}  {row['event']:<14} {row['actor']}  "
                  f"{row['detail']}")
        return 0

    proposal = store.get(args.proposal_id)
    if proposal is None:
        print(f"unknown proposal {args.proposal_id}", file=sys.stderr)
        return 1
    if args.command == "show":
        print(_show(proposal))
        return 0
    try:
        decided = store.decide(args.proposal_id, args.command == "approve", getpass.getuser())
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(_show(decided))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
