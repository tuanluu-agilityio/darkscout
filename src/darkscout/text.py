"""Xử lý văn bản nhỏ."""

import html
import re

from bs4 import BeautifulSoup


def strip_html(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value))).strip()


def page_text(markup: str) -> str:
    """Rút phần chữ của một trang HTML, gồm cả tiêu đề và mô tả trong thẻ meta."""
    soup = BeautifulSoup(markup, "html.parser")
    head = [soup.title.get_text(strip=True)] if soup.title else []
    for selector in ('meta[name="description"]', 'meta[property="og:description"]'):
        if (tag := soup.select_one(selector)) and tag.get("content"):
            head.append(str(tag["content"]))
    for tag in soup(["script", "style", "noscript", "svg", "template", "nav", "footer", "form"]):
        tag.decompose()
    lines = (re.sub(r"\s+", " ", line).strip() for line in soup.get_text("\n").splitlines())
    return "\n".join([*dict.fromkeys(head), *(line for line in lines if line)])
