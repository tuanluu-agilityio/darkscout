"""Danh sách nguồn. Thêm nguồn mới: viết module, thêm config, rồi thêm một dòng ở đây."""

from darkscout.config import Config
from darkscout.sources.base import Source
from darkscout.sources.github import GitHub
from darkscout.sources.hackernews import HackerNews
from darkscout.sources.rss import Rss

__all__ = ["Source", "enabled_sources"]


def enabled_sources(config: Config) -> list[Source]:
    available: list[tuple[bool, Source]] = [
        (config.sources.hackernews.enabled, HackerNews(config.sources.hackernews)),
        (config.sources.github.enabled, GitHub(config.sources.github)),
        (config.sources.rss.enabled, Rss(config.sources.rss)),
    ]
    return [source for enabled, source in available if enabled]
