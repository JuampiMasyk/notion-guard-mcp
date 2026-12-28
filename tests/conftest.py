from datetime import UTC, datetime

import pytest

from fake_notion import DB_TASKS, FakeNotion
from notion_guard.config import Settings, normalize_id
from notion_guard.service import Service
from notion_guard.store import Store


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def notion():
    return FakeNotion()


@pytest.fixture
def store(clock):
    return Store(":memory:", ttl_hours=24, clock=clock)


@pytest.fixture
def service(notion, store):
    settings = Settings(token="x", writable=frozenset({normalize_id(DB_TASKS)}))
    return Service(notion, store, settings)
