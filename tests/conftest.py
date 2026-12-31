import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest

from darkscout.config import Config, HttpConfig
from darkscout.http import HttpClient
from darkscout.models import Item
from darkscout.store import Store

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 31, 23, 37, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Chặn mọi kết nối thật: test chỉ được dùng MockTransport."""

    def refuse(*args, **kwargs):
        raise AssertionError("test không được gọi mạng thật")

    monkeypatch.setattr("socket.socket.connect", refuse)


@pytest.fixture
def config() -> Config:
    return Config.model_validate(
        {
            "topics": {
                "priority": {"ai": ["ai", "llm"], "dev": ["cli"], "oss": ["open source"]},
                "exclude": ["bitcoin", "casino"],
            },
            "storage": {"path": ":memory:"},
        }
    )


@pytest.fixture
def store() -> Store:
    return Store(":memory:")


def fixture_json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_http(handler, **config) -> tuple[HttpClient, list[float]]:
    waits: list[float] = []
    client = HttpClient(
        HttpConfig(**config), transport=httpx2.MockTransport(handler), sleep=waits.append
    )
    return client, waits


def make_item(url="https://example.com/a", *, hours=5.0, **kw) -> Item:
    defaults = {
        "source": "hackernews",
        "channel": "Hacker News",
        "title": "A tool",
        "metric": 50.0,
        "published_at": NOW - timedelta(hours=hours),
    }
    return Item(url=url, **(defaults | kw))
