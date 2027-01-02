"""Săn tin về ứng dụng và công cụ mới."""

import argparse
import logging
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from darkscout import editor, logs, render
from darkscout.config import Config, load_config
from darkscout.http import HttpClient
from darkscout.llm import Llm, LlmUnavailable
from darkscout.models import Draft, Story
from darkscout.pipeline import AllSourcesFailed, collect, shortlist
from darkscout.sources import enabled_sources
from darkscout.store import Store
from darkscout.telegram import Telegram, TelegramError

log = logging.getLogger("darkscout")
MAX_CONSECUTIVE_FAILURES = 3
VIETNAM = timezone(timedelta(hours=7))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="darkscout", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="in kết quả ra terminal, không gửi Telegram và không đánh dấu đã gửi",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="dừng sau bước chấm điểm bằng code, không cần API key (chỉ dùng với --dry-run)",
    )
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="chạy theo lịch: bỏ qua nếu hôm nay đã gửi, và gửi không kêu chuông",
    )
    args = parser.parse_args(argv)
    if args.no_llm and not args.dry_run:
        parser.error("--no-llm chỉ dùng được cùng --dry-run")
    needed = [] if args.no_llm else ["ANTHROPIC_API_KEY"]
    if not args.dry_run:
        needed += ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    if missing := [name for name in needed if not os.environ.get(name)]:
        parser.error(f"thiếu biến môi trường: {', '.join(missing)}")

    logs.setup()
    config = load_config(args.config)
    store, http = Store(config.storage.path), HttpClient(config.http)
    now = datetime.now(UTC)
    if args.scheduled and store.delivered_since(start_of_day(now)):
        log.info("Hôm nay đã gửi, bỏ qua lượt này")
        store.close()
        http.close()
        return 0
    telegram = None
    if not args.dry_run:
        telegram = Telegram(
            os.environ["TELEGRAM_BOT_TOKEN"],
            os.environ["TELEGRAM_CHAT_ID"],
            silent=args.scheduled,
        )
    stats: dict = {}
    try:
        return run(config, store, http, telegram, now, stats, use_llm=not args.no_llm)
    except (AllSourcesFailed, LlmUnavailable, TelegramError) as exc:
        log.error("%s", exc)
        stats["error"] = type(exc).__name__
        return 1
    finally:
        store.record_run(now, args.dry_run, stats)
        store.close()
        http.close()
        if telegram:
            telegram.close()


def start_of_day(now: datetime) -> datetime:
    """Mốc 2 giờ sáng giờ Việt Nam gần nhất, ngay trước lượt hẹn đầu tiên trong ngày."""
    local = now.astimezone(VIETNAM)
    start = local.replace(hour=2, minute=0, second=0, microsecond=0)
    return start if local >= start else start - timedelta(days=1)


def run(
    config: Config,
    store: Store,
    http: HttpClient,
    telegram: Telegram | None,
    now: datetime,
    stats: dict,
    *,
    use_llm: bool = True,
    llm: Llm | None = None,
) -> int:
    """Chạy một lượt. `telegram` là None khi chạy thử. Trả về mã thoát."""
    if telegram:
        telegram.check()
    result = collect(config, enabled_sources(config), http, store, now)
    stats |= result.stats
    candidates = shortlist(
        result.stories, config.limits.llm_candidates, config.limits.reserved_candidates
    )
    if not use_llm:
        print(render.ranking(candidates, now))
        return 0
    llm = llm or Llm(config.llm)
    try:
        ranked = editor.rate(candidates, llm, config)
        written = editor.write(ranked, llm, http, config)
    finally:
        stats["llm"] = vars(llm.usage)
        log.info(
            "Claude: %d lần gọi, %d token vào, %d token ra",
            llm.usage.calls,
            llm.usage.input_tokens,
            llm.usage.output_tokens,
        )
    stats["drafts"] = len(written)
    if candidates and not any(s.relevance is not None for s in candidates):
        log.error("Claude không chấm được tin nào")
        return 1
    if telegram is None:
        print(render.drafts(written))
        return 0
    stats["sent"] = deliver(written, telegram, store)
    return 0 if stats["sent"] == len(written) else 1


def deliver(written: list[tuple[Story, Draft]], telegram: Telegram, store: Store) -> int:
    """Gửi từng tin và đánh dấu ngay sau khi Telegram xác nhận."""
    sent = failures = 0
    for story, draft in written:
        try:
            message_id = telegram.send(story, draft)
        except TelegramError as exc:
            log.error("Không gửi được %r: %s", story.title, exc)
            failures += 1
            if failures >= MAX_CONSECUTIVE_FAILURES:
                log.error("Dừng gửi sau %d lỗi liên tiếp", failures)
                break
            continue
        failures = 0
        store.mark_sent(story, datetime.now(UTC), message_id)
        sent += 1
    log.info("Đã gửi %d/%d tin", sent, len(written))
    return sent
