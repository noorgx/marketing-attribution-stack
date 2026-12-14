"""Logs, metrics and traces. JSON logs with a request id, Prometheus metrics, optional OTLP traces."""

from __future__ import annotations

import logging
import sys

import structlog
from prometheus_client import Counter, Gauge, Histogram

EVENTS = Counter("attrib_events_total", "Events seen by the collector", ["stream", "outcome"])
COLLECT_SECONDS = Histogram(
    "attrib_collect_seconds", "Collector request time", buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 1)
)
DELIVERIES = Counter("attrib_deliveries_total", "Messages handled per destination", ["destination", "outcome"])
QUEUE_DEPTH = Gauge("attrib_queue_depth", "Messages waiting per subscription (local queue)", ["subscription"])
REPORT_CACHE = Counter("attrib_report_cache_total", "Report cache lookups", ["result"])


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(stream=sys.stdout, level=level.upper(), format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[level.upper()]),
        cache_logger_on_first_use=True,
    )


def configure_tracing(service: str, endpoint: str | None) -> bool:
    """Sends traces over OTLP/HTTP when an endpoint is set. Returns True if tracing is on."""
    if not endpoint:
        return False
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    return True
