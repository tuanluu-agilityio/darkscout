"""Repo GitHub mới đang tăng sao nhanh, qua Search API chính thức."""

import logging
import os
from datetime import datetime, timedelta

from darkscout.config import GitHubConfig
from darkscout.http import HttpClient
from darkscout.models import Item
from darkscout.urls import is_web_url

log = logging.getLogger(__name__)
API = "https://api.github.com/search/repositories"


def auth_headers() -> dict[str, str]:
    """Token là tùy chọn, chỉ giúp tăng rate limit."""
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    return headers


class GitHub:
    name = "github"

    def __init__(self, config: GitHubConfig) -> None:
        self.config = config

    def fetch(self, http: HttpClient, now: datetime) -> list[Item]:
        items: dict[int, Item] = {}
        for search in self.config.searches:
            since = (now - timedelta(days=search.created_within_days)).strftime("%Y-%m-%d")
            data = http.get(
                API,
                params={
                    "q": f"created:>={since} stars:>={search.min_stars} fork:false archived:false",
                    "sort": "stars",
                    "order": "desc",
                    "per_page": self.config.max_items_per_search,
                },
                headers=auth_headers(),
            ).json()
            if data.get("incomplete_results"):
                log.warning(
                    "GitHub trả kết quả chưa đầy đủ cho truy vấn %d ngày",
                    search.created_within_days,
                )
            for repo in data["items"]:
                items[repo["id"]] = _to_item(repo)
        return list(items.values())


def repo_facts(repo: dict) -> dict[str, str]:
    """Dữ kiện lấy thẳng từ API, không qua LLM. Mục nào không có thì không ghi."""
    license_id = (repo.get("license") or {}).get("spdx_id")
    facts = {
        "Giấy phép": license_id if license_id and license_id != "NOASSERTION" else "",
        "Ngôn ngữ": repo.get("language") or "",
        "Chủ đề": ", ".join(repo.get("topics") or []),
        "Số sao": str(repo["stargazers_count"]),
        "Tạo ngày": repo["created_at"][:10],
    }
    return {k: v for k, v in facts.items() if v}


def _to_item(repo: dict) -> Item:
    homepage = repo.get("homepage")
    return Item(
        source="github",
        channel="GitHub",
        title=repo["full_name"],
        url=repo["html_url"],
        published_at=datetime.fromisoformat(repo["created_at"]),
        summary=repo.get("description") or "",
        metric=float(repo["stargazers_count"]),
        homepage=homepage if is_web_url(homepage) else None,
        is_launch=True,
        facts=repo_facts(repo),
    )
