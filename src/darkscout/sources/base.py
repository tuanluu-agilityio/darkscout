"""Interface chung cho mọi nguồn tin."""

from datetime import datetime
from typing import Protocol

from darkscout.http import HttpClient
from darkscout.models import Item


class Source(Protocol):
    name: str

    def fetch(self, http: HttpClient, now: datetime) -> list[Item]:
        """Lấy tin mới. Được phép ném lỗi: pipeline sẽ ghi log và chạy tiếp nguồn khác."""
        ...
