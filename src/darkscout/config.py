"""Đọc và kiểm tra config.yaml. Khóa lạ hoặc gõ sai sẽ báo lỗi ngay."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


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


class Sources(Strict):
    hackernews: HackerNewsConfig = HackerNewsConfig()


class Weights(Strict):
    velocity: float = Field(0.35, ge=0)
    keywords: float = Field(0.25, ge=0)
    recency: float = Field(0.15, ge=0)
    mentions: float = Field(0.10, ge=0)
    launch: float = Field(0.15, ge=0)


class Scoring(Strict):
    weights: Weights = Weights()
    velocity_reference: dict[str, float] = {"hackernews": 40}
    neutral_velocity: float = Field(0.35, ge=0, le=1)
    recency_half_life_hours: float = Field(24, gt=0)


class Limits(Strict):
    llm_candidates: int = Field(30, gt=0)
    final_items: int = Field(10, gt=0, le=10)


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
    http: HttpConfig = HttpConfig()
    storage: Storage = Storage()


def load_config(path: Path) -> Config:
    with path.open(encoding="utf-8") as fh:
        return Config.model_validate(yaml.safe_load(fh) or {})
