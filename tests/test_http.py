import httpx2
import pytest
from conftest import make_http

from darkscout.http import HttpError, RateLimited


def test_retries_then_succeeds():
    replies = iter([httpx2.Response(503), httpx2.Response(200, text="ok")])
    http, waits = make_http(lambda request: next(replies))
    assert http.get("https://x.test/a").text == "ok"
    assert len(waits) == 1


def test_honours_retry_after():
    replies = iter([httpx2.Response(429, headers={"retry-after": "7"}), httpx2.Response(200)])
    http, waits = make_http(lambda request: next(replies))
    http.get("https://x.test/a")
    assert waits == [7.0]


def test_gives_up_when_server_asks_for_too_long():
    http, waits = make_http(lambda request: httpx2.Response(429, headers={"retry-after": "3600"}))
    with pytest.raises(RateLimited):
        http.get("https://x.test/a")
    assert waits == []


def test_github_exhausted_quota_is_rate_limit():
    headers = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "99999999999"}
    http, _ = make_http(lambda request: httpx2.Response(403, headers=headers))
    with pytest.raises(RateLimited):
        http.get("https://x.test/a")


def test_client_error_is_not_retried_and_hides_url():
    http, waits = make_http(lambda request: httpx2.Response(404))
    with pytest.raises(HttpError) as error:
        http.get("https://x.test/secret-path")
    assert waits == []
    assert "secret-path" not in str(error.value)


def test_timeout_is_retried_until_limit():
    def handler(request):
        raise httpx2.ReadTimeout("chậm")

    http, waits = make_http(handler, max_retries=2)
    with pytest.raises(HttpError):
        http.get("https://x.test/a")
    assert len(waits) == 2
