"""Reports API use case: named queries over the marts, cached per data version.

Cache-aside with a TTL. The cache key includes the data version (the dbt invocation id of the last
build), so a new pipeline run invalidates every entry without a purge call. One lock per key stops a
stampede when many requests miss at once.
"""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import date
from typing import Any

from cachetools import TTLCache

from attrib.domain.attribution import Model
from attrib.ports import ReportReader

MODELS = {m.value for m in Model} | {"markov"}

QUERIES = {
    "channels": """
        SELECT channel,
               sum(spend) AS spend,
               sum(conversions) AS conversions,
               sum(revenue) AS revenue,
               sum(new_customers) AS new_customers,
               sum(revenue) / nullif(sum(spend), 0) AS roas,
               sum(spend) / nullif(sum(conversions), 0) AS cpa,
               sum(spend) / nullif(sum(new_customers), 0) AS cac
        FROM {marts}.fct_channel_daily
        WHERE model = :model AND day BETWEEN :start AND :end
        GROUP BY channel
        ORDER BY revenue DESC
    """,
    "models": """
        SELECT channel, model, sum(conversions) AS conversions, sum(revenue) AS revenue
        FROM {marts}.fct_channel_daily
        WHERE day BETWEEN :start AND :end
        GROUP BY channel, model
        ORDER BY channel, model
    """,
}


class ReportService:
    def __init__(self, reader: ReportReader, ttl_seconds: float = 300, maxsize: int = 1000) -> None:
        self._reader = reader
        self._cache: TTLCache[str, tuple[str, list[dict[str, Any]]]] = TTLCache(maxsize=maxsize, ttl=ttl_seconds)
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self.hits = 0
        self.misses = 0

    def _lock(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def get(self, name: str, start: date, end: date, model: str = "linear") -> tuple[str, list[dict[str, Any]]]:
        """Returns (etag, rows). The etag changes when the data version or the query changes."""
        if name not in QUERIES:
            raise KeyError(name)
        if model not in MODELS:
            raise ValueError(f"unknown model {model}")
        version = self._reader.data_version()
        params = {"start": start, "end": end, "model": model}
        key = hashlib.sha256(json.dumps([version, name, params], default=str).encode()).hexdigest()[:32]
        cached = self._cache.get(key)
        if cached is not None:
            self.hits += 1
            return cached
        with self._lock(key):
            cached = self._cache.get(key)
            if cached is not None:
                self.hits += 1
                return cached
            self.misses += 1
            rows = self._reader.query(name, params)
            value = (key, rows)
            self._cache[key] = value
            return value
