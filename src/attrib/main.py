"""ASGI factories: uvicorn --factory attrib.main:collector_app (or worker_app, reports_app)."""

from __future__ import annotations

from fastapi import FastAPI

from attrib.app.collect import Collector
from attrib.app.reports import ReportService
from attrib.container import handlers, http_client, streams, wire
from attrib.observability import configure_logging, configure_tracing
from attrib.settings import Settings


def _instrument(app: FastAPI, service: str, settings: Settings) -> FastAPI:
    if configure_tracing(service, settings.otel_endpoint):
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,metrics")
    return app


def collector_app() -> FastAPI:
    from attrib.http.collector import create_app

    s = Settings()
    configure_logging(s.log_level)
    w = wire(s)
    app = create_app(
        Collector(w.queue),
        streams(s),
        s.allowed_origins,
        trusted_proxy_hops=s.trusted_proxy_hops,
        rate_per_second=s.rate_limit_per_second,
        burst=s.rate_limit_burst,
        max_body_bytes=s.max_body_bytes,
    )
    return _instrument(app, "attrib-collector", s)


def worker_app() -> FastAPI:
    from attrib.http.worker import create_app

    s = Settings()
    configure_logging(s.log_level)
    w = wire(s)
    single, _ = handlers(s, w, http_client())
    return _instrument(create_app(single), "attrib-worker", s)


def reports_app() -> FastAPI:
    from attrib.http.reports import create_app

    s = Settings()
    configure_logging(s.log_level)
    w = wire(s)
    service = ReportService(w.reports, ttl_seconds=s.report_cache_ttl)
    return _instrument(create_app(service, [k.get_secret_value() for k in s.report_api_keys]), "attrib-reports", s)
