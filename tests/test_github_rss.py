import httpx2
import pytest
from conftest import FIXTURES, NOW, fixture_json, make_http

from darkscout.config import Feed, GitHubConfig, GitHubSearch, RssConfig
from darkscout.sources.github import GitHub
from darkscout.sources.rss import FeedError, Rss


def test_github_parses_real_response_and_sends_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    data, requests = fixture_json("github_search.json"), []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, json=data)

    config = GitHubConfig(
        searches=[
            GitHubSearch(created_within_days=14, min_stars=200),
            GitHubSearch(created_within_days=3, min_stars=40),
        ]
    )
    items = GitHub(config).fetch(make_http(handler)[0], NOW)
    assert len(items) == len(data["items"])  # hai truy vấn trùng nhau được gộp
    assert items[0].metric == data["items"][0]["stargazers_count"]
    assert items[0].facts["Số sao"] == str(data["items"][0]["stargazers_count"])
    assert requests[0].url.params["q"].startswith("created:>=2026-12-17 stars:>=200")
    assert requests[0].headers["authorization"] == "Bearer tok"


def test_github_unknown_license_is_left_out():
    repo = fixture_json("github_search.json")["items"][0]
    repo |= {"license": {"spdx_id": "NOASSERTION"}, "homepage": ""}
    http, _ = make_http(lambda r: httpx2.Response(200, json={"items": [repo]}))
    item = GitHub(GitHubConfig()).fetch(http, NOW)[0]
    assert "Giấy phép" not in item.facts
    assert item.homepage is None


def rss_handler(request):
    if request.url.host == "github.com":
        return httpx2.Response(200, content=(FIXTURES / "releases.atom").read_bytes())
    if request.url.host == "blog.test":
        return httpx2.Response(200, content=(FIXTURES / "blog.rss").read_bytes())
    if request.url.host == "html.test":
        return httpx2.Response(200, text="<html><body>đăng nhập</body></html>")
    return httpx2.Response(404)


def rss(*urls, releases=()):
    config = RssConfig(feeds=[Feed(name=u, url=u) for u in urls], github_releases=list(releases))
    return Rss(config).fetch(make_http(rss_handler)[0], NOW)


def test_rss_keeps_recent_dated_entries():
    items = rss("https://blog.test/feed")
    assert [(i.title, i.summary, i.is_launch) for i in items] == [("New CLI", "Hi", False)]


def test_releases_take_latest_stable_only():
    items = rss(releases=["acme/tool"])
    assert [(i.title, i.summary) for i in items] == [("tool v2.0.0", "New Faster & smaller")]


def test_one_broken_feed_does_not_stop_others():
    assert len(rss("https://gone.test", "https://html.test", "https://blog.test")) == 1


def test_all_feeds_broken_raises():
    with pytest.raises(FeedError):
        rss("https://gone.test", "https://html.test")
