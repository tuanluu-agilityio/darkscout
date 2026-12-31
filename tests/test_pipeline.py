import pytest
from conftest import NOW, make_http, make_item

from darkscout.models import Story
from darkscout.pipeline import AllSourcesFailed, collect, shortlist


class Fake:
    def __init__(self, name, items=None):
        self.name, self.items = name, items

    def fetch(self, http, now):
        if self.items is None:
            raise RuntimeError("hỏng")
        return self.items


def run(config, store, *sources):
    http, _ = make_http(lambda request: None)
    return collect(config, sources, http, store, NOW)


def test_broken_source_does_not_stop_others(config, store):
    result = run(config, store, Fake("bad"), Fake("good", [make_item()]))
    assert len(result.stories) == 1
    assert result.stats["sources"] == {"bad": "lỗi: RuntimeError", "good": 1}


def test_all_sources_broken_raises(config, store):
    with pytest.raises(AllSourcesFailed):
        run(config, store, Fake("a"), Fake("b"))


def test_drops_sent_and_excluded(config, store):
    store.mark_sent(Story([make_item("https://old.dev")]), NOW, 1)
    result = run(
        config,
        store,
        Fake(
            "s",
            [
                make_item("https://old.dev/?utm_source=x"),
                make_item("https://new.dev"),
                make_item("https://coin.dev", title="Bitcoin"),
            ],
        ),
    )
    assert [s.url for s in result.stories] == ["https://new.dev"]
    assert (result.stats["already_sent"], result.stats["excluded"]) == (1, 1)


def test_shortlist_reserves_places():
    github = [Story([make_item(f"https://g/{n}", source="github")], score=90 - n) for n in range(5)]
    rss = [Story([make_item(f"https://r/{n}", source="rss")], score=10 - n) for n in range(3)]
    picked = shortlist(github + rss, 4, {"rss": 2, "hackernews": 2})
    assert picked == [github[0], github[1], rss[0], rss[1]]
