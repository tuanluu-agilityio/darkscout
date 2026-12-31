"""Gộp các tin cùng nói về một thứ."""

from collections import Counter

from darkscout.models import Item, Story
from darkscout.urls import canonicalize


def merge(items: list[Item]) -> list[Story]:
    """Gộp theo URL chuẩn hóa, và theo trang chủ mà repo khai báo.

    Trang chủ dùng chung cho nhiều repo (ví dụ trang của một tổ chức) không được dùng để gộp.
    """
    homepages = {id(i): canonicalize(i.homepage) for i in items if i.homepage}
    shared = {
        home
        for home, count in Counter(
            home for home, _ in {(homepages[id(i)], i.key) for i in items if id(i) in homepages}
        ).items()
        if count > 1
    }
    groups: list[tuple[set[str], list[Item]]] = []
    for item in items:
        keys = {item.key}
        home = homepages.get(id(item))
        if home and home not in shared:
            keys.add(home)
        matched = [g for g in groups if g[0] & keys]
        merged_keys, merged_items = set(keys), []
        for group in matched:
            merged_keys |= group[0]
            merged_items += group[1]
            groups.remove(group)
        groups.append((merged_keys, [*merged_items, item]))
    return [Story(items=members) for _, members in groups]
