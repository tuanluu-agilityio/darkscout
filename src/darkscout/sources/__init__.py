"""Danh sách nguồn. Thêm nguồn mới: viết module, thêm config, rồi thêm một dòng ở đây."""

from darkscout.config import Config
from darkscout.sources.base import Source
from darkscout.sources.hackernews import HackerNews

__all__ = ["Source", "enabled_sources"]


def enabled_sources(config: Config) -> list[Source]:
    available: list[tuple[bool, Source]] = [
        (config.sources.hackernews.enabled, HackerNews(config.sources.hackernews)),
    ]
    return [source for enabled, source in available if enabled]
