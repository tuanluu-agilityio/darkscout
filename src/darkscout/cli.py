"""Săn tin về ứng dụng và công cụ mới."""

import argparse
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from darkscout import editor, render
from darkscout.config import load_config
from darkscout.http import HttpClient
from darkscout.llm import Llm, LlmUnavailable
from darkscout.pipeline import AllSourcesFailed, collect, shortlist
from darkscout.sources import enabled_sources
from darkscout.store import Store

log = logging.getLogger("darkscout")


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
    args = parser.parse_args(argv)
    if args.no_llm and not args.dry_run:
        parser.error("--no-llm chỉ dùng được cùng --dry-run")
    if not args.dry_run:
        parser.error("chưa hỗ trợ gửi Telegram, hãy thêm --dry-run")
    if not args.no_llm and not os.environ.get("ANTHROPIC_API_KEY"):
        parser.error("thiếu biến môi trường ANTHROPIC_API_KEY (hoặc thêm --dry-run --no-llm)")
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    for noisy in ("httpx2", "httpcore2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    config = load_config(args.config)
    now = datetime.now(UTC)
    store, http = Store(config.storage.path), HttpClient(config.http)
    stats: dict = {}
    try:
        result = collect(config, enabled_sources(config), http, store, now)
        stats = result.stats
        candidates = shortlist(
            result.stories, config.limits.llm_candidates, config.limits.reserved_candidates
        )
        if args.no_llm:
            print(render.ranking(candidates, now))
            return 0
        llm = Llm(config.llm)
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
        print(render.drafts(written))
        return 0
    except (AllSourcesFailed, LlmUnavailable) as exc:
        log.error("%s", exc)
        stats["error"] = type(exc).__name__
        return 1
    finally:
        store.record_run(now, args.dry_run, stats)
        http.close()
        store.close()
