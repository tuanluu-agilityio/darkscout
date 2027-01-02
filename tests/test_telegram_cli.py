import json
import logging
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from conftest import NOW, make_http, make_item
from test_llm_editor import draft_json, fake_llm, rating

from darkscout import cli, editor
from darkscout.logs import RedactingFormatter
from darkscout.models import Draft, Story
from darkscout.store import Store
from darkscout.telegram import Telegram, TelegramError, message

TOKEN = "123:bi-mat"
OK = {"ok": True, "result": {"message_id": 7}}


def bot(*replies):
    queue, requests, waits = list(replies), [], []

    def handler(request):
        requests.append(request)
        reply = queue.pop(0) if queue else httpx2.Response(200, json=OK)
        if isinstance(reply, Exception):
            raise reply
        return reply

    telegram = Telegram(TOKEN, "42", transport=httpx2.MockTransport(handler), sleep=waits.append)
    return telegram, requests, waits


def pair(n=0, **draft):
    fields = {
        "name": "A <b>",
        "what_it_does": "x & y",
        "why_notable": "z",
        "pricing": "chưa rõ",
        "license": "MIT",
        "post": "nháp <i>",
        "self_check": ["kiểm tra"],
    } | draft
    return Story([make_item(f"https://x.dev/{n}")]), Draft(**fields)


def test_message_escapes_html_and_stays_under_limit():
    text = message(*pair())
    assert "A &lt;b&gt;" in text
    assert "<pre>nháp &lt;i&gt;</pre>" in text
    longest = message(
        *pair(
            name="n" * 120,
            what_it_does="a" * 500,
            why_notable="b" * 500,
            pricing="c" * 200,
            license="d" * 100,
            post="e" * 499,
            self_check=["f" * 999] * 6,
        )
    )
    assert len(longest) < 4096


def test_waits_for_retry_after():
    limited = httpx2.Response(429, json={"ok": False, "parameters": {"retry_after": 5}})
    telegram, _, waits = bot(limited)
    assert telegram.send(*pair()) == 7
    assert waits[0] == 5


def test_ambiguous_timeout_is_not_resent():
    telegram, requests, _ = bot(httpx2.ReadTimeout("chậm"))
    with pytest.raises(TelegramError):
        telegram.send(*pair())
    assert len(requests) == 1


def test_errors_never_contain_token():
    for reply in (
        httpx2.Response(401, json={"ok": False, "description": "Unauthorized"}),
        httpx2.ReadTimeout(f"https://api.telegram.org/bot{TOKEN}"),
    ):
        with pytest.raises(TelegramError) as error:
            bot(reply)[0].check()
        assert TOKEN not in str(error.value)


def test_bot_id_as_chat_id_is_explained():
    with pytest.raises(TelegramError, match="id của chính bot"):
        Telegram(TOKEN, "123").check()


def test_log_redacts_secrets(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-that")
    try:
        raise ValueError("key sk-that")
    except ValueError as exc:
        info = (type(exc), exc, exc.__traceback__)
    record = logging.LogRecord("x", logging.ERROR, "", 0, "gọi với %s", ("sk-that",), info)
    assert "sk-that" not in RedactingFormatter("%(message)s").format(record)


def test_only_confirmed_messages_are_marked_sent(store):
    bad = httpx2.Response(400, json={"ok": False, "description": "Bad Request"})
    good = httpx2.Response(200, json=OK)
    telegram, _, _ = bot(good, bad, good)
    items = [pair(n) for n in range(3)]
    assert cli.deliver(items, telegram, store) == 2
    assert [store.is_sent(s) for s, _ in items] == [True, False, True]


def test_second_run_sends_nothing_again(config, store, monkeypatch):
    class Fake:
        name = "fake"

        def fetch(self, http, now):
            return [make_item("https://x.dev/1")]

    monkeypatch.setattr(cli, "enabled_sources", lambda config: [Fake()])
    monkeypatch.setattr(editor, "read_source", lambda story, http, limit: draft_json()["post"])
    telegram, requests, _ = bot()
    http, _ = make_http(lambda request: None)

    llm, calls = fake_llm({"ratings": [rating(0)]}, draft_json())
    assert cli.run(config, store, http, telegram, NOW, {}, llm=llm) == 0
    texts = [json.loads(r.content).get("text") for r in requests]
    assert sum(t is not None for t in texts) == 1

    llm, calls = fake_llm()
    assert cli.run(config, store, http, telegram, NOW, {}, llm=llm) == 0
    assert calls == []  # không còn tin mới nên không gọi Claude
    assert len(requests) == 3  # thêm đúng một lần kiểm tra chat


def test_missing_secrets_are_named(monkeypatch, capsys):
    for name in ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit):
        cli.main([])
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_start_of_day_is_two_am_vietnam():
    # 23:37 UTC = 6:37 sáng, mốc là 2:00 sáng cùng ngày = 19:00 UTC.
    assert cli.start_of_day(NOW) == NOW.replace(hour=19, minute=0)
    # 1:30 sáng vẫn thuộc ngày hôm trước.
    early = NOW.replace(hour=18, minute=30)
    assert cli.start_of_day(early) == (early - timedelta(days=1)).replace(hour=19, minute=0)


@pytest.mark.parametrize(
    ("hours_ago", "dry_run", "stats", "expected"),
    [
        (1, False, {"drafts": 9, "sent": 9}, True),
        (
            1,
            False,
            {"drafts": 0, "sent": 0},
            True,
        ),  # không có tin đáng gửi, không chạy lại tốn tiền
        (1, False, {"drafts": 9, "sent": 0}, False),
        (1, False, {"error": "LlmUnavailable"}, False),
        (1, True, {"drafts": 9}, False),
        (9, False, {"drafts": 9, "sent": 9}, False),  # lượt của ngày hôm trước
    ],
)
def test_delivered_since(store, hours_ago, dry_run, stats, expected):
    store.record_run(NOW - timedelta(hours=hours_ago), dry_run, stats)
    assert store.delivered_since(cli.start_of_day(NOW)) is expected


def test_scheduled_run_skips_when_already_sent(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.setenv(name, "1")
    config = tmp_path / "c.yaml"
    config.write_text(f"topics: {{priority: {{}}}}\nstorage: {{path: '{tmp_path}/d.db'}}\n")
    db = Store(tmp_path / "d.db")
    db.record_run(datetime.now(UTC), False, {"drafts": 2, "sent": 2})
    db.close()
    monkeypatch.setattr(cli, "run", lambda *a, **k: pytest.fail("không được chạy"))
    assert cli.main(["--config", str(config), "--scheduled"]) == 0


def test_silent_flag_is_sent():
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx2.Response(200, json=OK)

    Telegram(
        TOKEN, "42", silent=True, transport=httpx2.MockTransport(handler), sleep=lambda s: None
    ).send(*pair())
    assert requests[0]["disable_notification"] is True
