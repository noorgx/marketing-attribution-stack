"""Collector use case: validate each event, drop recent duplicates, enrich, publish."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from cachetools import TTLCache
from pydantic import TypeAdapter, ValidationError

from attrib.domain.enrich import RequestContext, Stream, enrich
from attrib.domain.events import MAX_EVENTS_PER_BATCH, CollectEvent
from attrib.ports import EventQueue

_EVENT = TypeAdapter(CollectEvent)


class BatchTooLarge(ValueError):
    pass


@dataclass(slots=True)
class Rejected:
    index: int
    reason: str


@dataclass(slots=True)
class CollectResult:
    accepted: int = 0
    duplicates: int = 0
    rejected: list[Rejected] = field(default_factory=list)


class RecentIds:
    """Per-instance first line of dedupe for client retries. The real dedupe is downstream."""

    def __init__(self, maxsize: int = 200_000, ttl_seconds: float = 900) -> None:
        self._seen: TTLCache[str, bool] = TTLCache(maxsize=maxsize, ttl=ttl_seconds)

    def seen(self, key: str) -> bool:
        return key in self._seen

    def add(self, keys: Sequence[str]) -> None:
        for key in keys:
            self._seen[key] = True


class Collector:
    def __init__(self, queue: EventQueue, recent: RecentIds | None = None) -> None:
        self._queue = queue
        self._recent = recent or RecentIds()

    def collect(self, raw_events: Sequence[Any], stream: Stream, ctx: RequestContext) -> CollectResult:
        if len(raw_events) > MAX_EVENTS_PER_BATCH:
            raise BatchTooLarge(f"at most {MAX_EVENTS_PER_BATCH} events per request")
        result = CollectResult()
        enriched = []
        keys: list[str] = []
        for i, raw in enumerate(raw_events):
            try:
                event = _EVENT.validate_python(raw)
            except ValidationError as exc:
                err = exc.errors()[0]
                where = ".".join(str(p) for p in err["loc"])
                result.rejected.append(Rejected(i, f"{where}: {err['msg']}" if where else err["msg"]))
                continue
            key = f"{stream.stream_id}:{event.event_id}"
            if key in keys or self._recent.seen(key):
                result.duplicates += 1
                continue
            keys.append(key)
            enriched.append(enrich(event, stream, ctx))
        if enriched:
            self._queue.publish(enriched)  # raises on failure; ids are remembered only after a publish
            self._recent.add(keys)
        result.accepted = len(enriched)
        return result
