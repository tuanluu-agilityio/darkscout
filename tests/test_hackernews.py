from datetime import timedelta

import httpx2
from conftest import NOW, fixture_json, make_http

from darkscout.config import HackerNewsConfig
from darkscout.sources.hackernews import HackerNews


def fetch(show, story):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx2.Response(200, json=show if request.url.params["tags"] == "show_hn" else story)

    http, _ = make_http(handler)
    return HackerNews(HackerNewsConfig()).fetch(http, NOW), requests


def test_parses_real_response():
    show, story = fixture_json("hn_show_hn.json"), fixture_json("hn_story.json")
    items, requests = fetch(show, story)
    ids = {h["objectID"] for h in show["hits"] + story["hits"]}
    assert len(items) == len(ids)
    assert not any(i.title.lower().startswith("show hn") for i in items)
    since = int((NOW - timedelta(hours=24)).timestamp())
    assert requests[0].url.params["numericFilters"] == f"created_at_i>{since},points>=3"


def test_text_post_links_to_discussion_and_strips_html():
    hit = {
        "objectID": "1",
        "title": "Show HN: Thing – a CLI",
        "points": 5,
        "url": None,
        "created_at_i": int(NOW.timestamp()),
        "story_text": "It&#x27;s <b>open</b><p>source",
    }
    items, _ = fetch({"hits": [hit]}, {"hits": []})
    assert items[0].url == "https://news.ycombinator.com/item?id=1"
    assert items[0].title == "Thing – a CLI"
    assert items[0].summary == "It's open source"
    assert items[0].is_launch
