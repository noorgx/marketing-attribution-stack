"""Destination handlers. One subscription per destination, so a slow or failing destination never
blocks the others and each one retries on its own."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

import structlog
from pydantic import ValidationError

from attrib.app.errors import PermanentError, RetryableError
from attrib.domain.events import EnrichedEvent
from attrib.domain.ga4_row import to_ga4_row
from attrib.ports import DeadLetterSink, DeliveryLog, Destination, EventSink

log = structlog.get_logger()


class Outcome(StrEnum):
    DONE = "done"  # ack
    SKIPPED = "skipped"  # ack: not wanted by this destination, or already sent
    RETRY = "retry"  # nack: redeliver with backoff, DLQ after max attempts
    DEAD = "dead"  # ack after writing to the DLQ


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    error: str | None = None


Handler = Callable[[bytes], Result]


def parse(body: bytes) -> EnrichedEvent:
    try:
        return EnrichedEvent.model_validate_json(body)
    except ValidationError as exc:
        raise PermanentError(f"invalid message: {exc.errors()[0]['msg']}") from exc


def warehouse_handler(sink: EventSink, dlq: DeadLetterSink) -> Handler:
    """Writes the GA4-shaped row. Duplicates are fine: staging dedupes on event_id.
    Events without analytics consent are not stored."""

    def handle(body: bytes) -> Result:
        try:
            event = parse(body)
            if not event.consent.analytics:
                return Result(Outcome.SKIPPED)
            sink.write_events([to_ga4_row(event)])
            return Result(Outcome.DONE)
        except PermanentError as exc:
            dlq.dead_letter("warehouse", body, str(exc))
            return Result(Outcome.DEAD, str(exc))
        except RetryableError as exc:
            return Result(Outcome.RETRY, str(exc))

    return handle


def destination_handler(dest: Destination, deliveries: DeliveryLog, dlq: DeadLetterSink) -> Handler:
    """Sends to an outside API at most once per event_id, as far as a crash between send and mark allows."""

    def handle(body: bytes) -> Result:
        try:
            event = parse(body)
        except PermanentError as exc:
            dlq.dead_letter(dest.name, body, str(exc))
            return Result(Outcome.DEAD, str(exc))
        if not dest.wants(event):
            return Result(Outcome.SKIPPED)
        if not deliveries.claim(dest.name, event.event_id):
            return Result(Outcome.SKIPPED)
        try:
            dest.send(event)
        except RetryableError as exc:
            deliveries.release(dest.name, event.event_id)
            return Result(Outcome.RETRY, str(exc))
        except PermanentError as exc:
            deliveries.release(dest.name, event.event_id)
            dlq.dead_letter(dest.name, body, str(exc))
            log.warning("dead_letter", destination=dest.name, event_id=event.event_id, error=str(exc))
            return Result(Outcome.DEAD, str(exc))
        deliveries.mark_sent(dest.name, event.event_id)
        return Result(Outcome.DONE)

    return handle


BatchHandler = Callable[[list[bytes]], list[Result]]


def warehouse_batch_handler(sink: EventSink, dlq: DeadLetterSink) -> BatchHandler:
    """Batch form for the local pull worker: one file per batch instead of one per event."""

    def handle(bodies: list[bytes]) -> list[Result]:
        results: list[Result | None] = [None] * len(bodies)
        rows = []
        idx = []
        for i, body in enumerate(bodies):
            try:
                event = parse(body)
                if not event.consent.analytics:
                    results[i] = Result(Outcome.SKIPPED)
                    continue
                rows.append(to_ga4_row(event))
                idx.append(i)
            except PermanentError as exc:
                dlq.dead_letter("warehouse", body, str(exc))
                results[i] = Result(Outcome.DEAD, str(exc))
        if rows:
            try:
                sink.write_events(rows)
                outcome = Result(Outcome.DONE)
            except RetryableError as exc:
                outcome = Result(Outcome.RETRY, str(exc))
            for i in idx:
                results[i] = outcome
        return [r for r in results if r is not None]

    return handle
