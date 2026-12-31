"""Dòng lệnh darkscout."""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from darkscout import render
from darkscout.config import load_config
from darkscout.http import HttpClient
from darkscout.pipeline import AllSourcesFailed, collect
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
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    if not args.dry_run:
        parser.error("chưa hỗ trợ gửi Telegram, hãy thêm --dry-run")

    config = load_config(args.config)
    now = datetime.now(UTC)
    store, http = Store(config.storage.path), HttpClient(config.http)
    try:
        result = collect(config, enabled_sources(config), http, store, now)
        store.record_run(now, args.dry_run, result.stats)
        print(render.ranking(result.stories[: config.limits.final_items], now))
    except AllSourcesFailed as exc:
        log.error("%s", exc)
        return 1
    finally:
        http.close()
        store.close()
    return 0
