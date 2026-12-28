"""Settings read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def normalize_id(value: str) -> str:
    """Notion accepts IDs with or without dashes. Compare them without."""
    return value.replace("-", "").strip().lower()


@dataclass(frozen=True)
class Settings:
    token: str = ""
    writable: frozenset[str] = field(default_factory=frozenset)
    db_path: str = "./notion_guard.db"
    ttl_hours: int = 24
    notion_version: str = "2022-06-28"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ) if env is None else env
        raw = env.get("NOTION_GUARD_WRITABLE", "")
        writable = frozenset(normalize_id(x) for x in raw.split(",") if x.strip())
        return cls(
            token=env.get("NOTION_TOKEN", ""),
            writable=writable,
            db_path=env.get("NOTION_GUARD_DB", "./notion_guard.db"),
            ttl_hours=int(env.get("NOTION_GUARD_TTL_HOURS", "24")),
            notion_version=env.get("NOTION_VERSION", "2022-06-28"),
        )

    def can_write(self, database_id: str | None) -> bool:
        return bool(database_id) and normalize_id(database_id) in self.writable
