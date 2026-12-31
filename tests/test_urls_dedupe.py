import pytest
from conftest import make_item

from darkscout.dedupe import merge
from darkscout.urls import canonicalize


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://www.Example.com/a/", "https://example.com/a"),
        ("https://example.com/a?utm_source=x&b=2&a=1&ref=hn", "https://example.com/a?a=1&b=2"),
        ("https://example.com/a#section", "https://example.com/a"),
        ("https://example.com/#/app", "https://example.com#/app"),
        ("https://example.com:8080/", "https://example.com:8080"),
        ("https://github.com/Foo/Bar.git", "https://github.com/foo/bar"),
        ("https://github.com/Foo/Bar/tree/main", "https://github.com/foo/bar"),
        ("https://github.com/Foo/Bar/blob/main/README.md", "https://github.com/foo/bar"),
        (
            "https://github.com/foo/bar/releases/tag/v1",
            "https://github.com/foo/bar/releases/tag/v1",
        ),
    ],
)
def test_canonicalize(raw, expected):
    assert canonicalize(raw) == expected


def test_merge_same_url():
    stories = merge(
        [
            make_item("https://github.com/Foo/Bar"),
            make_item("http://github.com/foo/bar/?utm_source=hn", channel="Blog"),
            make_item("https://example.com/other"),
        ]
    )
    assert sorted(len(s.items) for s in stories) == [1, 2]


def test_merge_by_repo_homepage():
    stories = merge(
        [
            make_item("https://tool.dev"),
            make_item("https://github.com/foo/tool", homepage="https://www.tool.dev/"),
        ]
    )
    assert len(stories) == 1


def test_shared_homepage_does_not_merge_different_repos():
    stories = merge(
        [
            make_item("https://github.com/org/one", homepage="https://org.dev"),
            make_item("https://github.com/org/two", homepage="https://org.dev"),
        ]
    )
    assert len(stories) == 2
