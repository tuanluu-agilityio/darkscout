"""RSS/Atom: blog, changelog và GitHub releases khai báo trong config."""

import calendar
import logging
import re
from datetime import UTC, datetime, timedelta

import feedparser

from darkscout.config import RssConfig
from darkscout.http import HttpClient, HttpError
from darkscout.models import Item
from darkscout.text import strip_html
from darkscout.urls import is_web_url

log = logging.getLogger(__name__)
SUMMARY_LIMIT = 2000


class FeedError(Exception):
    pass


class Rss:
    name = "rss"

    def __init__(self, config: RssConfig) -> None:
        self.config = config
        self._skip = re.compile(config.skip_release_pattern, re.IGNORECASE)

    def fetch(self, http: HttpClient, now: datetime) -> list[Item]:
        since = now - timedelta(hours=self.config.max_age_hours)
        feeds = [(f.name, f.url, None) for f in self.config.feeds] + [
            (repo, f"https://github.com/{repo}/releases.atom", repo)
            for repo in self.config.github_releases
        ]
        items: list[Item] = []
        failed = 0
        for name, url, repo in feeds:
            try:
                entries = _parse(http.get(url).content)
            except (HttpError, FeedError) as exc:
                log.error("Feed %s lỗi: %s", name, exc)
                failed += 1
                continue
            found = [
                i
                for e in entries
                if (i := self._to_item(e, name, repo))
                and since <= i.published_at <= now + timedelta(hours=1)
            ]
            found.sort(key=lambda i: i.published_at, reverse=True)
            # Mỗi repo chỉ lấy bản phát hành mới nhất.
            found = found[: 1 if repo else self.config.max_items_per_feed]
            log.info("Feed %s: %d mục, %d mục còn mới", name, len(entries), len(found))
            items += found
        if feeds and failed == len(feeds):
            raise FeedError("mọi feed đều lỗi")
        return items

    def _to_item(self, entry: dict, name: str, repo: str | None) -> Item | None:
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        title, link = strip_html(entry.get("title") or ""), entry.get("link")
        if not stamp or not title or not is_web_url(link):
            return None
        if repo and self._skip.search(f"{title} {link.rsplit('/', 1)[-1]}"):
            return None
        content = entry.get("content") or [{}]
        body = content[0].get("value") or entry.get("summary") or ""
        return Item(
            source="rss",
            channel=name,
            title=f"{repo.split('/')[1]} {title}" if repo else title,
            url=link,
            published_at=datetime.fromtimestamp(calendar.timegm(stamp), UTC),
            summary=strip_html(body)[:SUMMARY_LIMIT],
            is_launch=repo is not None,
        )


def _parse(content: bytes) -> list[dict]:
    parsed = feedparser.parse(content)
    # Nhiều feed sai chuẩn nhẹ vẫn đọc được, chỉ báo lỗi khi không nhận ra định dạng feed.
    if not parsed.version:
        raise FeedError("nội dung không phải RSS/Atom")
    return parsed.entries
