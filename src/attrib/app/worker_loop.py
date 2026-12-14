"""Pull worker for the local queue. Production uses Pub/Sub push to http/worker.py instead."""

from __future__ import annotations

import threading
from collections.abc import Callable

import structlog

from attrib.adapters.local_queue import LocalQueue
from attrib.app.deliver import BatchHandler, Handler, Outcome, Result
from attrib.observability import DELIVERIES, QUEUE_DEPTH

log = structlog.get_logger()


def run_once(
    queue: LocalQueue, handlers: dict[str, Handler], batch: dict[str, BatchHandler], max_messages: int = 200
) -> int:
    """Handles one pull per subscription. Returns messages handled."""
    handled = 0
    for sub in queue.subscriptions:
        msgs = queue.pull(sub, max_messages)
        if not msgs:
            QUEUE_DEPTH.labels(sub).set(0)
            continue
        results: list[Result] = (
            batch[sub]([m.body for m in msgs]) if sub in batch else [handlers[sub](m.body) for m in msgs]
        )
        for msg, result in zip(msgs, results, strict=True):
            DELIVERIES.labels(sub, result.outcome.value).inc()
            if result.outcome is Outcome.RETRY:
                if queue.nack(msg, result.error or "retry"):
                    log.warning("dead_letter", subscription=sub, message_id=msg.id, error=result.error)
            else:
                queue.ack(msg.id)
        handled += len(msgs)
        QUEUE_DEPTH.labels(sub).set(queue.depth(sub))
    return handled


def run_forever(
    queue: LocalQueue,
    handlers: dict[str, Handler],
    batch: dict[str, BatchHandler],
    stop: threading.Event,
    idle_sleep: float = 0.5,
    on_idle: Callable[[], None] | None = None,
) -> None:
    log.info("worker_started", subscriptions=list(queue.subscriptions))
    while not stop.is_set():
        if run_once(queue, handlers, batch) == 0:
            if on_idle:
                on_idle()
            stop.wait(idle_sleep)
    log.info("worker_stopped")
