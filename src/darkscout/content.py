"""Đọc trang gốc hoặc README để có dữ liệu viết nháp."""

import logging
import re

from darkscout.http import HttpClient, HttpError
from darkscout.models import Story
from darkscout.sources.github import auth_headers, repo_facts
from darkscout.text import page_text

log = logging.getLogger(__name__)
REPO = re.compile(r"^https://github\.com/([\w.-]+/[\w.-]+)$")
MIN_CHARS = 200  # ít hơn mức này thì không đủ dữ liệu để viết mà không đoán


def read_source(story: Story, http: HttpClient, limit: int) -> str | None:
    """Trả về văn bản nguồn, hoặc None nếu không đủ thông tin."""
    parts = [i.summary for i in story.items if i.summary]
    if repo := next((m.group(1) for k in sorted(story.keys) if (m := REPO.match(k))), None):
        parts += _read_repo(story, repo, http)
    elif not story.url.startswith("https://news.ycombinator.com/"):
        try:
            parts.append(page_text(http.get_page(story.url)))
        except HttpError as exc:
            log.warning("Không đọc được trang gốc của %r: %s", story.title, exc)
    text = "\n\n".join(dict.fromkeys(parts)).strip()
    if len(text) < MIN_CHARS:
        log.warning("Bỏ %r: trang gốc quá ít nội dung", story.title)
        return None
    return text[:limit]


def _read_repo(story: Story, repo: str, http: HttpClient) -> list[str]:
    base = f"https://api.github.com/repos/{repo}"
    parts = []
    try:
        if not any(i.source == "github" for i in story.items):
            data = http.get(base, headers=auth_headers()).json()
            story.primary.facts.update(repo_facts(data))
            parts.append(data.get("description") or "")
        headers = auth_headers() | {"Accept": "application/vnd.github.raw+json"}
        parts.append(http.get(f"{base}/readme", headers=headers).text)
    except HttpError as exc:
        log.warning("Không đọc được README của %s: %s", repo, exc)
    return [p for p in parts if p]
