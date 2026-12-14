"""Pub/Sub queue for production. One topic, one push subscription per destination, DLQ topic."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent import futures

from google.api_core import exceptions as gexc
from google.cloud import pubsub_v1  # type: ignore[attr-defined]

from attrib.app.errors import RetryableError
from attrib.domain.events import EnrichedEvent

PUBLISH_TIMEOUT_S = 10.0


class PubSubQueue:
    def __init__(
        self, project: str, topic: str, dlq_topic: str, client: pubsub_v1.PublisherClient | None = None
    ) -> None:
        self._client = client or pubsub_v1.PublisherClient(
            batch_settings=pubsub_v1.types.BatchSettings(max_messages=100, max_latency=0.01)
        )
        self._topic = self._client.topic_path(project, topic)
        self._dlq = self._client.topic_path(project, dlq_topic)

    def publish(self, events: Sequence[EnrichedEvent]) -> None:
        pending = [
            self._client.publish(self._topic, e.model_dump_json().encode(), event_id=e.event_id, name=e.name, v="1")
            for e in events
        ]
        try:
            for f in futures.as_completed(pending, timeout=PUBLISH_TIMEOUT_S):
                f.result()
        except (futures.TimeoutError, gexc.GoogleAPICallError) as exc:
            raise RetryableError(f"pubsub publish: {type(exc).__name__}") from exc

    def dead_letter(self, destination: str, body: bytes, error: str) -> None:
        self._client.publish(self._dlq, body, destination=destination, error=error[:1024]).result(
            timeout=PUBLISH_TIMEOUT_S
        )
