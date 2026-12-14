"""Interfaces at module edges. Adapters implement them; use cases depend only on these."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from attrib.domain.events import EnrichedEvent
from attrib.domain.markov import ChannelEffect, PathCount
from attrib.domain.spend import SpendRow, SpendWindow


class EventQueue(Protocol):
    """Fan-out queue: one publish reaches every destination subscription."""

    def publish(self, events: Sequence[EnrichedEvent]) -> None: ...


class DeadLetterSink(Protocol):
    def dead_letter(self, destination: str, body: bytes, error: str) -> None: ...


class DeliveryLog(Protocol):
    """Remembers which (destination, event_id) pairs were sent, for destinations that do not dedupe."""

    def claim(self, destination: str, event_id: str) -> bool:
        """True if this caller should send. False if already sent, or another worker holds a live claim."""
        ...

    def mark_sent(self, destination: str, event_id: str) -> None: ...

    def release(self, destination: str, event_id: str) -> None: ...


class EventSink(Protocol):
    """Raw event storage shaped like the GA4 export."""

    def write_events(self, rows: Sequence[dict[str, Any]]) -> None: ...


class SpendStore(Protocol):
    def replace_spend(self, window: SpendWindow, rows: Sequence[SpendRow]) -> int:
        """Replaces every row of the window's platform and account between start and end. Returns rows written."""
        ...


class SpendSource(Protocol):
    platform_name: str

    def fetch(self, window: SpendWindow) -> list[SpendRow]: ...


class Destination(Protocol):
    """An outside system events are forwarded to (GA4, Meta)."""

    name: str

    def wants(self, event: EnrichedEvent) -> bool: ...

    def send(self, event: EnrichedEvent) -> None: ...


class AttributionStore(Protocol):
    def journey_paths(self) -> list[PathCount]: ...

    def write_markov(self, effects: Sequence[ChannelEffect], conversion_probability: float, journeys: int) -> None: ...


class ReportReader(Protocol):
    def data_version(self) -> str: ...

    def query(self, sql_name: str, params: dict[str, Any]) -> list[dict[str, Any]]: ...
