"""Collector HTTP API. Takes events from the browser tag (fetch or sendBeacon) and from server-side GTM."""

from __future__ import annotations

import json
import time
from typing import Any

from cachetools import TTLCache
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from attrib.app.collect import BatchTooLarge, Collector
from attrib.app.errors import RetryableError
from attrib.domain.enrich import RequestContext, Stream
from attrib.domain.events import CollectEvent
from attrib.http.common import install, problem
from attrib.observability import COLLECT_SECONDS, EVENTS


class CollectRequest(BaseModel):
    """Request body. Content-Type application/json, or text/plain for navigator.sendBeacon."""

    events: list[CollectEvent] = Field(min_length=1, max_length=25)


class RejectedOut(BaseModel):
    index: int
    reason: str


class CollectResponse(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[RejectedOut]


class TokenBuckets:
    """Per-client-IP token bucket, in memory per instance."""

    def __init__(self, rate: float, burst: int, clock: Any = time.monotonic) -> None:
        self._rate = rate
        self._burst = float(burst)
        self._clock = clock
        self._buckets: TTLCache[str, tuple[float, float]] = TTLCache(maxsize=100_000, ttl=600)

    def take(self, key: str) -> float:
        """0 if allowed, else seconds until the next token."""
        now = self._clock()
        tokens, last = self._buckets.get(key, (self._burst, float(now)))
        tokens = min(self._burst, tokens + (now - last) * self._rate)
        if tokens >= 1:
            self._buckets[key] = (tokens - 1, now)
            return 0.0
        self._buckets[key] = (tokens, now)
        return float((1 - tokens) / self._rate)


def client_ip(request: Request, hops: int) -> str | None:
    """Cloud Run and most load balancers append the real client IP to X-Forwarded-For."""
    xff = request.headers.get("x-forwarded-for")
    if hops and xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else None


def create_app(
    collector: Collector,
    streams: dict[str, Stream],
    allowed_origins: list[str],
    *,
    trusted_proxy_hops: int = 1,
    rate_per_second: float = 20.0,
    burst: int = 100,
    max_body_bytes: int = 64 * 1024,
) -> FastAPI:
    app = FastAPI(title="attrib collector", version="1.0.0")
    install(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["POST"],
        allow_headers=["content-type", "x-stream-key"],
        max_age=86400,
    )
    buckets = TokenBuckets(rate_per_second, burst)

    @app.post(
        "/v1/events",
        status_code=202,
        response_model=CollectResponse,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/CollectRequest"}}},
            },
            "parameters": [
                {
                    "name": "k",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string"},
                    "description": "Stream key, for sendBeacon",
                },
                {"name": "x-stream-key", "in": "header", "required": False, "schema": {"type": "string"}},
            ],
        },
        responses={
            400: {"description": "Body is not JSON"},
            401: {"description": "Unknown stream key"},
            413: {"description": "Body or batch too large"},
            422: {"description": "No valid event in the batch"},
            429: {"description": "Rate limited"},
            503: {"description": "Queue unavailable, retry"},
        },
    )
    async def collect(request: Request) -> Any:
        started = time.perf_counter()
        key = request.headers.get("x-stream-key") or request.query_params.get("k") or ""
        stream = streams.get(key)
        if stream is None:
            return problem(401, "Unknown stream key")
        ip = client_ip(request, trusted_proxy_hops)
        wait = buckets.take(ip or "unknown")
        if wait:
            EVENTS.labels(stream.stream_id, "rate_limited").inc()
            return problem(429, "Too many requests", headers={"Retry-After": str(max(1, int(wait + 0.999)))})
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_body_bytes:
            return problem(413, "Body too large", f"max {max_body_bytes} bytes")
        raw = await request.body()
        if len(raw) > max_body_bytes:
            return problem(413, "Body too large", f"max {max_body_bytes} bytes")
        try:
            body = json.loads(raw)
            events = body["events"]
            if not isinstance(events, list) or not events:
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return problem(400, "Body must be JSON with a non-empty events list")
        ctx = RequestContext(ip=ip, user_agent=request.headers.get("user-agent"), received_ts_us=time.time_ns() // 1000)
        try:
            result = collector.collect(events, stream, ctx)
        except BatchTooLarge as exc:
            return problem(413, "Batch too large", str(exc))
        except RetryableError:
            EVENTS.labels(stream.stream_id, "queue_error").inc(len(events))
            return problem(503, "Queue unavailable", headers={"Retry-After": "5"})
        finally:
            COLLECT_SECONDS.observe(time.perf_counter() - started)
        EVENTS.labels(stream.stream_id, "accepted").inc(result.accepted)
        EVENTS.labels(stream.stream_id, "duplicate").inc(result.duplicates)
        EVENTS.labels(stream.stream_id, "rejected").inc(len(result.rejected))
        rejected = [{"index": r.index, "reason": r.reason} for r in result.rejected]
        if result.accepted == 0 and result.duplicates == 0:
            return problem(422, "No valid event", rejected=rejected)
        return JSONResponse(
            {"accepted": result.accepted, "duplicates": result.duplicates, "rejected": rejected}, status_code=202
        )

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            from fastapi.openapi.utils import get_openapi

            schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
            defs = CollectRequest.model_json_schema(ref_template="#/components/schemas/{model}")
            components = schema.setdefault("components", {}).setdefault("schemas", {})
            components.update(defs.pop("$defs", {}))
            components["CollectRequest"] = defs
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> dict[str, str]:
        return {"status": "ready"}

    return app
