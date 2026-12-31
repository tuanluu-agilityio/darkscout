"""HTTP client có timeout, retry và tôn trọng rate limit."""

import email.utils
import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx2

from darkscout.config import HttpConfig

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class HttpError(Exception):
    """Lỗi HTTP đã rút gọn: chỉ có host và mã lỗi, không có URL đầy đủ hay header."""


class RateLimited(HttpError):
    pass


class HttpClient:
    def __init__(
        self,
        config: HttpConfig,
        *,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._sleep = sleep
        self._client = httpx2.Client(
            timeout=config.timeout_seconds,
            headers={"User-Agent": config.user_agent},
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def get(
        self, url: str, *, params: dict | None = None, headers: dict | None = None
    ) -> httpx2.Response:
        host = urlsplit(url).hostname
        for attempt in range(self.config.max_retries + 1):
            last = attempt == self.config.max_retries
            wait = min(2**attempt + random.random(), self.config.max_wait_seconds)  # noqa: S311
            try:
                response = self._client.get(url, params=params, headers=headers)
            except httpx2.TransportError as exc:
                reason = type(exc).__name__
                if last:
                    raise HttpError(f"{host}: {reason}") from None
            else:
                if response.is_success:
                    return response
                status = response.status_code
                reason = f"HTTP {status}"
                limited = status == 429 or _quota_exhausted(response)
                if status not in RETRY_STATUS and not limited:
                    raise HttpError(f"{host}: {reason}")
                if limited or "retry-after" in response.headers:
                    asked = _server_wait(response)
                    if asked is not None and asked > self.config.max_wait_seconds:
                        raise RateLimited(f"{host}: {reason}, phải chờ {asked:.0f} giây")
                    wait = asked if asked is not None else wait
                if last:
                    raise (RateLimited if limited else HttpError)(f"{host}: {reason}")
            log.warning("%s: %s, thử lại sau %.1f giây", host, reason, wait)
            self._sleep(wait)
        raise AssertionError("không tới được đây")


def _quota_exhausted(response: httpx2.Response) -> bool:
    # GitHub báo hết quota bằng 403 kèm remaining = 0, hoặc 403 kèm Retry-After.
    return response.status_code == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
    )


def _server_wait(response: httpx2.Response) -> float | None:
    if value := response.headers.get("retry-after"):
        if value.isdigit():
            return float(value)
        try:
            when = email.utils.parsedate_to_datetime(value)
        except ValueError:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0.0, (when - datetime.now(UTC)).total_seconds())
    reset = response.headers.get("x-ratelimit-reset", "")
    if response.headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
        return max(0.0, int(reset) - time.time()) + 1
    return None
