"""Chuẩn hóa URL để nhận ra cùng một trang dưới nhiều dạng link."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit

TRACKING = re.compile(r"^(utm_.*|ref|ref_src|ref_source|referrer|fbclid|gclid|mc_[ce]id|igshid)$")
GITHUB_ROOT = re.compile(
    r"^(/[^/]+/[^/]+?)(?:\.git)?(?:/tree/[^/]+|/blob/[^/]+/readme(?:\.\w+)?)?$"
)


def canonicalize(url: str) -> str:
    """Trả về khóa so sánh, không phải link để bấm."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").removeprefix("www.")
    try:
        port = parts.port
    except ValueError:
        port = None
    if port and port not in (80, 443):
        host = f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/")
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not TRACKING.match(k.lower())
    )
    if host == "github.com":
        path = path.lower()  # GitHub không phân biệt hoa thường
        if match := GITHUB_ROOT.match(path):
            path = match.group(1)
            query = []
    key = f"https://{host}{path}"
    if query:
        key += "?" + urlencode(query)
    # Trang một-trang dùng #/ hoặc #! làm đường dẫn thật, còn #muc-luc thì bỏ.
    if parts.fragment.startswith(("/", "!")):
        key += "#" + parts.fragment
    return key


def is_web_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False
