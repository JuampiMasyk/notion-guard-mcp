"""SQLite store for proposals and the audit log.

A proposal moves through: pending -> approved -> applied, or pending -> rejected.
Pending and approved proposals expire after a TTL. Every state change and every
write to Notion is appended to the audit table, which is never updated.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,              -- 'update' or 'create'
    database_id TEXT NOT NULL,
    page_id TEXT,                    -- null for 'create'
    page_title TEXT NOT NULL,
    changes TEXT NOT NULL,           -- JSON: {property: {"from": old, "to": new}}
    payload TEXT NOT NULL,           -- JSON: Notion properties payload
    base_edited_time TEXT,           -- page.last_edited_time when proposed
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    proposal_id TEXT NOT NULL,
    event TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def utcnow() -> datetime:
    return datetime.now(UTC)


class Store:
    def __init__(self, path: str, ttl_hours: int = 24, clock=utcnow):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)
        self._ttl = timedelta(hours=ttl_hours)
        self._clock = clock

    def _audit(self, proposal_id: str, event: str, actor: str, detail: str = "") -> None:
        self._db.execute(
            "INSERT INTO audit (at, proposal_id, event, actor, detail) VALUES (?, ?, ?, ?, ?)",
            (self._clock().isoformat(), proposal_id, event, actor, detail),
        )

    def create(
        self,
        *,
        kind: str,
        database_id: str,
        page_id: str | None,
        page_title: str,
        changes: dict[str, Any],
        payload: dict[str, Any],
        base_edited_time: str | None,
        reason: str,
    ) -> dict[str, Any]:
        now = self._clock()
        proposal_id = "prop_" + secrets.token_hex(4)
        with self._db:
            self._db.execute(
                "INSERT INTO proposals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, NULL, NULL)",
                (
                    proposal_id,
                    kind,
                    database_id,
                    page_id,
                    page_title,
                    json.dumps(changes, ensure_ascii=False),
                    json.dumps(payload, ensure_ascii=False),
                    base_edited_time,
                    reason,
                    now.isoformat(),
                    (now + self._ttl).isoformat(),
                ),
            )
            self._audit(proposal_id, "proposed", "agent", reason)
        return self.get(proposal_id)

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if row is None:
            return None
        proposal = dict(row)
        proposal["changes"] = json.loads(proposal["changes"])
        proposal["payload"] = json.loads(proposal["payload"])
        expired = datetime.fromisoformat(proposal["expires_at"]) <= self._clock()
        if expired and proposal["status"] in ("pending", "approved"):
            proposal["status"] = "expired"
        return proposal

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT id FROM proposals ORDER BY created_at DESC").fetchall()
        proposals = [self.get(row["id"]) for row in rows]
        return [p for p in proposals if status is None or p["status"] == status]

    def decide(self, proposal_id: str, approve: bool, actor: str) -> dict[str, Any]:
        proposal = self.get(proposal_id)
        if proposal is None:
            raise KeyError(proposal_id)
        if proposal["status"] != "pending":
            raise ValueError(f"proposal is {proposal['status']}, only pending ones can be decided")
        status = "approved" if approve else "rejected"
        with self._db:
            self._db.execute(
                "UPDATE proposals SET status = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                (status, actor, self._clock().isoformat(), proposal_id),
            )
            self._audit(proposal_id, status, actor)
        return self.get(proposal_id)

    def mark_applied(self, proposal_id: str, detail: str) -> dict[str, Any]:
        with self._db:
            self._db.execute("UPDATE proposals SET status = 'applied' WHERE id = ?", (proposal_id,))
            self._audit(proposal_id, "applied", "agent", detail)
        return self.get(proposal_id)

    def record_refusal(self, proposal_id: str, detail: str) -> None:
        with self._db:
            self._audit(proposal_id, "apply_refused", "agent", detail)

    def audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]
