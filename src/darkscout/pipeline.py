"""Nối các bước: lấy tin, gộp, lọc, chấm điểm."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from darkscout.config import Config
from darkscout.dedupe import merge
from darkscout.http import HttpClient
from darkscout.models import Item, Story
from darkscout.scoring import Scorer
from darkscout.sources import Source
from darkscout.store import Store

log = logging.getLogger(__name__)


class AllSourcesFailed(Exception):
    pass


@dataclass
class Collected:
    stories: list[Story]
    stats: dict = field(default_factory=dict)


def fetch_all(
    sources: Sequence[Source], http: HttpClient, now: datetime
) -> tuple[list[Item], dict[str, int | str]]:
    items: list[Item] = []
    result: dict[str, int | str] = {}
    for source in sources:
        try:
            found = source.fetch(http, now)
        except Exception as exc:
            # Một nguồn hỏng không được làm dừng các nguồn khác.
            log.error("Nguồn %s lỗi: %s: %s", source.name, type(exc).__name__, exc)
            result[source.name] = f"lỗi: {type(exc).__name__}"
        else:
            log.info("Nguồn %s: %d tin", source.name, len(found))
            result[source.name] = len(found)
            items += found
    if result and all(isinstance(v, str) for v in result.values()):
        raise AllSourcesFailed("mọi nguồn đều lỗi")
    return items, result


def shortlist(stories: list[Story], limit: int, reserved: dict[str, int]) -> list[Story]:
    """Lấy các tin điểm cao nhất, nhưng giữ sẵn một số chỗ cho từng nguồn trong `reserved`."""
    picked: list[Story] = []
    for source, count in reserved.items():
        matching = [s for s in stories if any(i.source == source for i in s.items)]
        picked += [s for s in matching[:count] if s not in picked]
    picked = picked[:limit]
    picked += [s for s in stories if s not in picked][: limit - len(picked)]
    return sorted(picked, key=lambda s: s.score, reverse=True)


def collect(
    config: Config, sources: Sequence[Source], http: HttpClient, store: Store, now: datetime
) -> Collected:
    """Trả về các tin chưa gửi, không thuộc chủ đề loại bỏ, xếp theo điểm sơ bộ."""
    items, per_source = fetch_all(sources, http, now)
    stories = merge(items)
    scorer = Scorer(config, store, now)
    fresh = [s for s in stories if not store.is_sent(s)]
    kept = [s for s in fresh if not scorer.excluded(s)]
    for story in kept:
        scorer.score(story)
    kept.sort(key=lambda s: s.score, reverse=True)
    store.record_metrics(items, now)  # ghi sau khi chấm để không so với chính lần chạy này
    store.prune_metrics(now, config.storage.metrics_retention_days)
    stats = {
        "sources": per_source,
        "items": len(items),
        "stories": len(stories),
        "already_sent": len(stories) - len(fresh),
        "excluded": len(fresh) - len(kept),
        "candidates": len(kept),
    }
    log.info(
        "%d tin, còn %d sau khi gộp; bỏ %d đã gửi, %d thuộc chủ đề loại bỏ",
        len(items),
        len(stories),
        stats["already_sent"],
        stats["excluded"],
    )
    return Collected(kept, stats)
