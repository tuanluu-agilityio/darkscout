"""HTTP client có timeout, retry và tôn trọng rate limit."""

import email.utils
import ipaddress
import logging
import random
import socket
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx2

from darkscout.config import HttpConfig
from darkscout.urls import is_web_url

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_REDIRECTS = 5
TEXT_TYPES = {"text/html", "application/xhtml+xml", "text/plain", "text/markdown"}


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

    def get_page(self, url: str, max_bytes: int = 2_000_000) -> str:
        """Đọc một trang web bất kỳ: chỉ địa chỉ công khai, chỉ văn bản, có trần dung lượng."""
        for attempt in range(2):
            try:
                return self._read_page(url, max_bytes)
            except httpx2.TransportError as exc:
                if attempt:
                    host = urlsplit(url).hostname
                    raise HttpError(f"{host}: {type(exc).__name__}") from None
                self._sleep(2)
        raise AssertionError("không tới được đây")

    def _read_page(self, url: str, max_bytes: int) -> str:
        for _ in range(MAX_REDIRECTS + 1):
            _require_public(url)
            host = urlsplit(url).hostname
            with self._client.stream("GET", url, follow_redirects=False) as response:
                if response.has_redirect_location:
                    url = urljoin(url, response.headers["location"])
                    continue
                if not response.is_success:
                    raise HttpError(f"{host}: HTTP {response.status_code}")
                kind = response.headers.get("content-type", "").split(";")[0].strip()
                if kind not in TEXT_TYPES:
                    raise HttpError(f"{host}: không đọc được loại nội dung {kind or 'không rõ'}")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) >= max_bytes:
                        break
                return body[:max_bytes].decode(response.encoding or "utf-8", errors="replace")
        raise HttpError("chuyển hướng quá nhiều lần")


def _require_public(url: str) -> None:
    """Link lấy từ web không được trỏ vào mạng nội bộ, ví dụ địa chỉ metadata của máy chủ."""
    if not is_web_url(url):
        raise HttpError("link không phải http(s)")
    host = urlsplit(url).hostname or ""
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return  # không phân giải được thì request bên dưới sẽ tự lỗi (hoặc proxy phân giải hộ)
    if any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise HttpError(f"{host}: địa chỉ nội bộ, bỏ qua")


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
