"""Log ra stderr và che mọi giá trị bí mật, kể cả trong traceback."""

import logging
import os
import sys

SECRETS = ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GITHUB_TOKEN")


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for name in SECRETS:
            if value := os.environ.get(name):
                text = text.replace(value, "***")
        return text


def setup() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(RedactingFormatter("%(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Các thư viện HTTP log cả URL, mà URL của Telegram chứa token.
    for noisy in ("httpx2", "httpcore2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
