"""Hacker News qua API Algolia: Show HN và bài điểm cao trong khoảng thời gian gần đây."""

import html
import re
from datetime import UTC, datetime

from darkscout.config import HackerNewsConfig
from darkscout.http import HttpClient
from darkscout.models import Item
from darkscout.urls import canonicalize, is_web_url

API = "https://hn.algolia.com/api/v1/search_by_date"
PREFIX = re.compile(r"^(show|launch) hn\s*[:–-]\s*", re.IGNORECASE)


class HackerNews:
    name = "hackernews"

    def __init__(self, config: HackerNewsConfig) -> None:
        self.config = config

    def fetch(self, http: HttpClient, now: datetime) -> list[Item]:
        since = int(now.timestamp()) - self.config.window_hours * 3600
        queries = (
            ("show_hn", self.config.show_hn_min_points),
            ("story", self.config.top_min_points),
        )
        items: dict[str, Item] = {}
        for tag, min_points in queries:
            response = http.get(
                API,
                params={
                    "tags": tag,
                    "numericFilters": f"created_at_i>{since},points>={min_points}",
                    "hitsPerPage": self.config.max_items,
                },
            )
            for hit in response.json()["hits"]:
                if item := _to_item(hit):
                    item.is_launch = tag == "show_hn" or _is_launch(hit)
                    items[str(hit["objectID"])] = item
        return list(items.values())


def _is_launch(hit: dict) -> bool:
    is_repo = canonicalize(hit.get("url") or "").startswith("https://github.com/")
    return is_repo or bool(PREFIX.match(hit["title"]))


def _to_item(hit: dict) -> Item | None:
    title = (hit.get("title") or "").strip()
    if not title or not hit.get("created_at_i"):
        return None
    discussion = f"https://news.ycombinator.com/item?id={hit['objectID']}"
    url = hit.get("url")
    text = re.sub(r"<[^>]+>", " ", hit.get("story_text") or "")
    return Item(
        source="hackernews",
        channel="Hacker News",
        title=PREFIX.sub("", title),
        url=url if is_web_url(url) else discussion,
        published_at=datetime.fromtimestamp(hit["created_at_i"], UTC),
        summary=re.sub(r"\s+", " ", html.unescape(text)).strip(),
        metric=float(hit.get("points") or 0),
        discussion_url=discussion,
    )
