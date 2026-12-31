"""Chấm điểm sơ bộ bằng code, không dùng LLM. Điểm nằm trong khoảng 0 tới 100."""

import math
import re
from datetime import datetime, timedelta

from darkscout.config import Config
from darkscout.models import Item, Story
from darkscout.store import Store

MIN_AGE_HOURS = 2.0  # tránh tin vừa đăng vài phút có tốc độ ảo


def _pattern(words: list[str]) -> re.Pattern[str]:
    # Gạch ngang và khoảng trắng coi như nhau: "open source" khớp cả "open-source".
    parts = (re.escape(w.lower()).replace(r"\ ", r"[\s-]+") for w in words)
    return re.compile(rf"(?<![\w-])(?:{'|'.join(parts)})(?![\w-])", re.IGNORECASE)


class Scorer:
    def __init__(self, config: Config, store: Store, now: datetime) -> None:
        self.config = config.scoring
        self.store = store
        self.now = now
        self._topics = {name: _pattern(w) for name, w in config.topics.priority.items() if w}
        self._exclude = _pattern(config.topics.exclude) if config.topics.exclude else None

    def excluded(self, story: Story) -> bool:
        return bool(self._exclude and self._exclude.search(story.text))

    def velocity(self, item: Item) -> float | None:
        """Mức tăng mỗi giờ: so với lần chạy trước nếu có, nếu không thì chia đều theo tuổi."""
        if item.metric is None:
            return None
        previous = self.store.previous_metric(item.source, item.key, self.now - timedelta(hours=1))
        if previous:
            value, at = previous
            hours = (self.now - at).total_seconds() / 3600
            return max(0.0, (item.metric - value) / hours)
        age = (self.now - item.published_at).total_seconds() / 3600
        return item.metric / max(age, MIN_AGE_HOURS)

    def score(self, story: Story) -> None:
        speeds = []
        for item in story.items:
            speed = self.velocity(item)
            if speed is not None:
                reference = self.config.velocity_reference.get(item.source, 40)
                speeds.append(min(1.0, math.log1p(speed) / math.log1p(reference)))
        age = max(0.0, (self.now - story.published_at).total_seconds() / 3600)
        story.topics = [name for name, rx in self._topics.items() if rx.search(story.text)]
        story.parts = {
            "velocity": max(speeds, default=self.config.neutral_velocity),
            "keywords": (0.0, 0.6, 0.85, 1.0)[min(3, len(story.topics))],
            "recency": 0.5 ** (age / self.config.recency_half_life_hours),
            "mentions": min(1.0, (len(story.channels) - 1) / 2),
            "launch": float(any(i.is_launch for i in story.items)),
        }
        weights = self.config.weights.model_dump()
        total = sum(weights.values()) or 1.0
        story.score = 100 * sum(weights[k] * v for k, v in story.parts.items()) / total
