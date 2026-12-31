"""Kiểu dữ liệu dùng chung giữa các bước."""

from dataclasses import dataclass, field
from datetime import datetime

from darkscout.urls import canonicalize


@dataclass
class Item:
    """Một tin lấy từ một nguồn."""

    source: str  # khóa nguồn: hackernews, github, rss
    channel: str  # tên hiển thị, ví dụ tên feed; dùng để đếm số nơi cùng nhắc
    title: str
    url: str
    published_at: datetime
    summary: str = ""
    metric: float | None = None  # điểm HN hoặc số sao
    discussion_url: str | None = None
    homepage: str | None = None
    is_launch: bool = False  # ra mắt sản phẩm hoặc bản phát hành, không phải bài báo
    facts: dict[str, str] = field(default_factory=dict)  # dữ kiện có cấu trúc, ví dụ giấy phép

    @property
    def key(self) -> str:
        return canonicalize(self.url)


@dataclass(frozen=True)
class Draft:
    """Nội dung một tin đã qua kiểm tra, sẵn sàng gửi."""

    name: str
    what_it_does: str
    why_notable: str
    pricing: str
    license: str
    post: str
    self_check: list[str]


@dataclass
class Story:
    """Một hoặc nhiều Item nói về cùng một thứ."""

    items: list[Item]
    score: float = 0.0
    parts: dict[str, float] = field(default_factory=dict)
    topics: list[str] = field(default_factory=list)
    relevance: int | None = None

    @property
    def primary(self) -> Item:
        # Ưu tiên mục có nhiều dữ kiện nhất (thường là repo GitHub), rồi tới số đo cao nhất.
        return max(self.items, key=lambda i: (len(i.facts), i.metric or 0))

    @property
    def title(self) -> str:
        return self.primary.title

    @property
    def url(self) -> str:
        return self.primary.url

    @property
    def keys(self) -> set[str]:
        return {i.key for i in self.items}

    @property
    def channels(self) -> list[str]:
        return sorted({i.channel for i in self.items})

    @property
    def published_at(self) -> datetime:
        return max(i.published_at for i in self.items)

    @property
    def text(self) -> str:
        return "\n".join(
            part for i in self.items for part in (i.title, i.summary, *i.facts.values()) if part
        )
