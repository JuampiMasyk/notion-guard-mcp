"""Settings read from environment variables."""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from pathlib import Path


def normalize_id(value: str) -> str:
    """Notion accepts IDs with or without dashes. Compare them without."""
    return value.replace("-", "").strip().lower()


def load_env_file(path: str | Path = ".env", env: MutableMapping[str, str] | None = None) -> int:
    """Copy KEY=VALUE lines from a .env file into the environment.

    Variables that are already set win, so a real environment variable always
    overrides the file. Returns how many variables were added. A missing file
    is not an error: in CI and in MCP clients the values come from the
    environment itself.
    """
    env = os.environ if env is None else env
    file = Path(path)
    if not file.is_file():
        return 0
    added = 0
    for line in file.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and key not in env:
            env[key] = value
            added += 1
    return added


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
