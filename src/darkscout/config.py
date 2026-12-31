"""Đọc và kiểm tra config.yaml. Khóa lạ hoặc gõ sai sẽ báo lỗi ngay."""

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Topics(Strict):
    priority: dict[str, list[str]]
    exclude: list[str] = []


class HackerNewsConfig(Strict):
    enabled: bool = True
    window_hours: int = Field(24, gt=0)
    show_hn_min_points: int = Field(3, ge=0)
    top_min_points: int = Field(100, ge=0)
    max_items: int = Field(200, gt=0, le=1000)


class GitHubSearch(Strict):
    created_within_days: int = Field(gt=0)
    min_stars: int = Field(ge=1)


class GitHubConfig(Strict):
    enabled: bool = True
    searches: list[GitHubSearch] = [GitHubSearch(created_within_days=14, min_stars=200)]
    max_items_per_search: int = Field(100, gt=0, le=100)


class Feed(Strict):
    name: str
    url: str


class RssConfig(Strict):
    enabled: bool = True
    max_age_hours: int = Field(72, gt=0)
    max_items_per_feed: int = Field(15, gt=0)
    feeds: list[Feed] = []
    github_releases: list[str] = []
    skip_release_pattern: str = r"nightly|alpha|beta|canary|preview|[-.]?rc\.?\d*"

    @field_validator("github_releases")
    @classmethod
    def _owner_slash_repo(cls, value: list[str]) -> list[str]:
        for repo in value:
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
                raise ValueError(f"{repo!r} phải có dạng owner/repo")
        return value


class Sources(Strict):
    hackernews: HackerNewsConfig = HackerNewsConfig()
    github: GitHubConfig = GitHubConfig()
    rss: RssConfig = RssConfig()


class Weights(Strict):
    velocity: float = Field(0.35, ge=0)
    keywords: float = Field(0.25, ge=0)
    recency: float = Field(0.15, ge=0)
    mentions: float = Field(0.10, ge=0)
    launch: float = Field(0.15, ge=0)


class Scoring(Strict):
    weights: Weights = Weights()
    velocity_reference: dict[str, float] = {"hackernews": 40, "github": 60}
    neutral_velocity: float = Field(0.35, ge=0, le=1)
    recency_half_life_hours: float = Field(24, gt=0)


class Limits(Strict):
    llm_candidates: int = Field(30, gt=0)
    final_items: int = Field(10, gt=0, le=10)
    # Số chỗ giữ sẵn cho từng nguồn, để nguồn nhiều tin không lấn hết nguồn khác.
    reserved_candidates: dict[str, int] = {}


class Writing(Strict):
    channel: str = "Threads"
    tone: str = "ngắn gọn, thực tế, không giật tít"
    max_chars: int = Field(500, ge=100)
    include_link: bool = True


Effort = Literal["low", "medium", "high", "xhigh", "max"]


class LlmConfig(Strict):
    model: str = "claude-opus-5-6"
    scoring_effort: Effort = "low"
    drafting_effort: Effort = "medium"
    max_calls: int = Field(20, gt=0)
    score_batch_size: int = Field(15, gt=0)
    min_relevance: int = Field(6, ge=0, le=10)
    content_chars: int = Field(15000, ge=1000)
    timeout_seconds: float = Field(180, gt=0)


class HttpConfig(Strict):
    timeout_seconds: float = Field(20, gt=0)
    max_retries: int = Field(3, ge=0)
    max_wait_seconds: float = Field(60, ge=0)
    user_agent: str = "darkscout/0.1"


class Storage(Strict):
    path: Path = Path("data/darkscout.db")
    metrics_retention_days: int = Field(60, gt=0)


class Config(Strict):
    topics: Topics
    sources: Sources = Sources()
    scoring: Scoring = Scoring()
    limits: Limits = Limits()
    writing: Writing = Writing()
    llm: LlmConfig = LlmConfig()
    http: HttpConfig = HttpConfig()
    storage: Storage = Storage()


def load_config(path: Path) -> Config:
    with path.open(encoding="utf-8") as fh:
        return Config.model_validate(yaml.safe_load(fh) or {})
