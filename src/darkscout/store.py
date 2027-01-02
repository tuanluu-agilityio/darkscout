"""SQLite: tin đã gửi, số liệu từng lần chạy và nhật ký chạy."""

import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from darkscout.models import Item, Story
from darkscout.urls import canonicalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS sent (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    sent_at TEXT NOT NULL,
    message_id INTEGER
);
CREATE TABLE IF NOT EXISTS metrics (
    source TEXT NOT NULL,
    key TEXT NOT NULL,
    run_at INTEGER NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (source, key, run_at)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS runs (
    started_at TEXT PRIMARY KEY,
    dry_run INTEGER NOT NULL,
    stats TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def is_sent(self, story: Story) -> bool:
        return any(
            self.db.execute("SELECT 1 FROM sent WHERE key = ?", (key,)).fetchone()
            for key in story.keys
        )

    def mark_sent(self, story: Story, at: datetime, message_id: int | None) -> None:
        """Lưu cả trang chủ của repo, để hôm sau HN đăng trang chủ đó cũng không gửi lại."""
        keys = story.keys | {canonicalize(i.homepage) for i in story.items if i.homepage}
        with self.db:
            self.db.executemany(
                "INSERT OR IGNORE INTO sent VALUES (?, ?, ?, ?)",
                [(key, story.title, at.isoformat(), message_id) for key in sorted(keys)],
            )

    def record_metrics(self, items: Iterable[Item], at: datetime) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO metrics VALUES (?, ?, ?, ?)",
                [
                    (i.source, i.key, int(at.timestamp()), i.metric)
                    for i in items
                    if i.metric is not None
                ],
            )

    def previous_metric(
        self, source: str, key: str, before: datetime
    ) -> tuple[float, datetime] | None:
        row = self.db.execute(
            "SELECT value, run_at FROM metrics WHERE source = ? AND key = ? AND run_at <= ? "
            "ORDER BY run_at DESC LIMIT 1",
            (source, key, int(before.timestamp())),
        ).fetchone()
        return (row[0], datetime.fromtimestamp(row[1], before.tzinfo)) if row else None

    def record_run(self, at: datetime, dry_run: bool, stats: dict) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?)",
                (at.isoformat(), int(dry_run), json.dumps(stats, ensure_ascii=False)),
            )

    def delivered_since(self, since: datetime) -> bool:
        """Đã có lượt gửi thật hoàn tất từ `since` chưa, kể cả lượt không có tin nào đáng gửi."""
        rows = self.db.execute(
            "SELECT stats FROM runs WHERE dry_run = 0 AND started_at >= ?",
            (since.astimezone(UTC).isoformat(),),
        )
        runs = [json.loads(row[0]) for row in rows]
        return any("sent" in r and (r["sent"] > 0 or r["drafts"] == 0) for r in runs)

    def prune_metrics(self, now: datetime, days: int) -> None:
        with self.db:
            self.db.execute(
                "DELETE FROM metrics WHERE run_at < ?",
                (int((now - timedelta(days=days)).timestamp()),),
            )
