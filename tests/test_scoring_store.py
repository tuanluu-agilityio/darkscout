from datetime import timedelta

from conftest import NOW, make_item

from darkscout.models import Story
from darkscout.scoring import Scorer


def test_velocity_uses_age_then_history(config, store):
    item = make_item(hours=10, metric=100)
    scorer = Scorer(config, store, NOW)
    assert scorer.velocity(item) == 10
    store.record_metrics([make_item(hours=10, metric=40)], NOW - timedelta(hours=6))
    assert scorer.velocity(item) == 10  # (100 - 40) / 6 giờ
    store.record_metrics([make_item(hours=10, metric=88)], NOW - timedelta(hours=3))
    assert scorer.velocity(item) == 4  # lấy mốc gần nhất


def test_very_recent_run_is_not_used_as_baseline(config, store):
    store.record_metrics([make_item(metric=49)], NOW - timedelta(minutes=5))
    assert Scorer(config, store, NOW).velocity(make_item(hours=5, metric=50)) == 10


def test_keywords_match_whole_words(config, store):
    scorer = Scorer(config, store, NOW)
    matching = Story([make_item(title="An open-source AI CLI")])
    other = Story([make_item(title="Rain in Spain, client email")])
    scorer.score(matching)
    scorer.score(other)
    assert matching.topics == ["ai", "dev", "oss"]
    assert other.topics == []
    assert matching.score > other.score


def test_more_channels_and_launch_score_higher(config, store):
    scorer = Scorer(config, store, NOW)
    one, two = Story([make_item()]), Story([make_item(), make_item(channel="Blog")])
    launch = Story([make_item(is_launch=True)])
    for story in (one, two, launch):
        scorer.score(story)
    assert two.score > one.score
    assert launch.score > one.score


def test_excluded_topic(config, store):
    scorer = Scorer(config, store, NOW)
    assert scorer.excluded(Story([make_item(title="Bitcoin wallet CLI")]))
    assert not scorer.excluded(Story([make_item(title="CLI")]))


def test_sent_covers_homepage(store):
    repo = Story([make_item("https://github.com/a/b", homepage="https://b.dev")])
    assert not store.is_sent(repo)
    store.mark_sent(repo, NOW, 1)
    assert store.is_sent(repo)
    assert store.is_sent(Story([make_item("https://b.dev/")]))
    # Repo khác cùng trang chủ vẫn là tin mới.
    assert not store.is_sent(Story([make_item("https://github.com/a/c", homepage="https://b.dev")]))
