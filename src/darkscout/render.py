"""In kết quả ra terminal."""

from datetime import datetime

from darkscout.models import Story


def _age(story: Story, now: datetime) -> str:
    hours = (now - story.published_at).total_seconds() / 3600
    return f"{hours:.0f} giờ" if hours < 48 else f"{hours / 24:.0f} ngày"


def ranking(stories: list[Story], now: datetime) -> str:
    lines = []
    for rank, story in enumerate(stories, 1):
        parts = "  ".join(f"{k}={v:.2f}" for k, v in story.parts.items())
        metrics = ", ".join(
            f"{i.channel} {i.metric:.0f}" if i.metric is not None else i.channel
            for i in story.items
        )
        topics = ", ".join(story.topics) or "không khớp chủ đề"
        lines += [
            f"{rank:>2}. [{story.score:4.1f}] {story.title}",
            f"    {story.url}",
            f"    {metrics} | {_age(story, now)} trước | {topics}",
            f"    {parts}",
        ]
    return "\n".join(lines) or "Không có tin nào."
