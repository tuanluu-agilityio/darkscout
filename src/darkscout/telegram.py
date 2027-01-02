"""Gửi tin qua Telegram Bot API. Token nằm trong URL nên không bao giờ log URL hay lỗi gốc."""

import html
import logging
import time
from collections.abc import Callable

import httpx2

from darkscout.models import Draft, Story

log = logging.getLogger(__name__)
API = "https://api.telegram.org"
MAX_WAIT = 60
PAUSE = 1.1  # Telegram khuyên không quá một tin mỗi giây trong một chat
CHECK_CHARS = 250


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(
        self,
        token: str,
        chat_id: str,
        *,
        timeout: float = 20,
        silent: bool = False,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base = f"{API}/bot{token}"
        self._chat_id = chat_id.strip()
        self._bot_id = token.split(":")[0]  # phần đầu của token là id của bot
        self._sleep = sleep
        self._silent = silent
        self._client = httpx2.Client(timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def check(self) -> None:
        """Kiểm tra gửi được vào chat này trước khi tốn tiền gọi Claude."""
        if self._chat_id == self._bot_id:
            raise TelegramError(
                "TELEGRAM_CHAT_ID đang là id của chính bot. Hãy dùng id của bạn: số ở "
                '"chat":{"id":...} trong getUpdates, sau khi bạn đã nhắn cho bot'
            )
        # Dòng "đang nhập" ngắn, bị từ chối giống hệt sendMessage nếu chat sai.
        self._post("sendChatAction", {"chat_id": self._chat_id, "action": "typing"})

    def send(self, story: Story, draft: Draft) -> int:
        """Gửi một tin, trả về message_id. Ném TelegramError nếu không chắc đã gửi được."""
        result = self._post(
            "sendMessage",
            {
                "chat_id": self._chat_id,
                "text": message(story, draft),
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
                "disable_notification": self._silent,
            },
        )
        self._sleep(PAUSE)
        return result["message_id"]

    def _post(self, method: str, payload: dict) -> dict:
        for attempt in range(3):
            wait = 2.0**attempt
            try:
                response = self._client.post(f"{self._base}/{method}", json=payload)
            except (httpx2.ConnectError, httpx2.ConnectTimeout) as exc:
                problem = type(exc).__name__  # chưa kết nối được nên thử lại là an toàn
            except httpx2.TransportError as exc:
                # Có thể Telegram đã nhận. Không thử lại ngay để khỏi gửi đúp.
                raise TelegramError(f"{method}: {type(exc).__name__}, không rõ đã gửi") from None
            else:
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                if response.is_success and body.get("ok"):
                    return body["result"]
                problem = f"HTTP {response.status_code} {body.get('description', '')}".strip()
                if response.status_code == 429:
                    wait = float(body.get("parameters", {}).get("retry_after", wait))
                elif response.status_code < 500:
                    raise TelegramError(f"{method}: {problem}")
            if attempt == 2 or wait > MAX_WAIT:
                break
            log.warning("Telegram %s: %s, thử lại sau %.0f giây", method, problem, wait)
            self._sleep(wait)
        raise TelegramError(f"{method}: {problem}")


def message(story: Story, draft: Draft) -> str:
    esc = html.escape
    checks = "\n".join(f"• {esc(line[:CHECK_CHARS])}" for line in draft.self_check)
    seen = ", ".join(
        f"{i.channel} {i.metric:.0f}" if i.metric is not None else i.channel for i in story.items
    )
    return (
        f"<b>{esc(draft.name)}</b>\n{esc(story.url)}\n\n"
        f"<b>Làm gì:</b> {esc(draft.what_it_does)}\n"
        f"<b>Đáng chú ý:</b> {esc(draft.why_notable)}\n"
        f"<b>Giá:</b> {esc(draft.pricing)}\n"
        f"<b>Giấy phép:</b> {esc(draft.license)}\n"
        f"<b>Nguồn:</b> {esc(seen)}\n\n"
        f"<b>Bản nháp</b> ({len(draft.post)} ký tự, chạm để copy)\n<pre>{esc(draft.post)}</pre>\n\n"
        f"<b>Tự kiểm tra:</b>\n{checks}"
    )
