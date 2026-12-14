"""Test helpers: event builders and in-memory fakes for the ports."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from attrib.domain.enrich import RequestContext, Stream, enrich
from attrib.domain.events import CollectEvent, EnrichedEvent

NOW_US = 1_796_000_000_000_000  # 2026-11-30
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
GRANTED = {
    "analytics_storage": "granted",
    "ad_storage": "granted",
    "ad_user_data": "granted",
    "ad_personalization": "granted",
}


def raw_event(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "event_id": "evt-00000001",
        "name": "page_view",
        "client_id": "123.456",
        "session_id": 1796000000,
        "timestamp_ms": NOW_US // 1000,
        "page_location": "https://shop.example.com/?utm_source=facebook&utm_medium=paid_social&utm_id=120&fbclid=abc",
        "consent": GRANTED,
    }
    base.update(over)
    return base


def enriched(**over: Any) -> EnrichedEvent:
    stream = Stream("web")
    ctx = RequestContext(ip="203.0.113.77", user_agent=UA, received_ts_us=NOW_US)
    return enrich(CollectEvent.model_validate(raw_event(**over)), stream, ctx)


class MemoryQueue:
    def __init__(self, fail: bool = False) -> None:
        self.events: list[EnrichedEvent] = []
        self.fail = fail

    def publish(self, events: Sequence[EnrichedEvent]) -> None:
        from attrib.app.errors import RetryableError

        if self.fail:
            raise RetryableError("down")
        self.events.extend(events)


class MemoryDlq:
    def __init__(self) -> None:
        self.items: list[tuple[str, bytes, str]] = []

    def dead_letter(self, destination: str, body: bytes, error: str) -> None:
        self.items.append((destination, body, error))


class MemoryDeliveries:
    def __init__(self) -> None:
        self.state: dict[tuple[str, str], str] = {}

    def claim(self, destination: str, event_id: str) -> bool:
        if (destination, event_id) in self.state:
            return False
        self.state[(destination, event_id)] = "claimed"
        return True

    def mark_sent(self, destination: str, event_id: str) -> None:
        self.state[(destination, event_id)] = "sent"

    def release(self, destination: str, event_id: str) -> None:
        self.state.pop((destination, event_id), None)


class MemorySink:
    def __init__(self, error: Exception | None = None) -> None:
        self.rows: list[dict[str, Any]] = []
        self.error = error

    def write_events(self, rows: Sequence[dict[str, Any]]) -> None:
        if self.error:
            raise self.error
        self.rows.extend(rows)
