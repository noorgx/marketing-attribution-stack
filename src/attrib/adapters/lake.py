"""Local lake: Parquet files that dbt-duckdb reads as sources. Used for local runs and CI.

Layout:
  events/event_date=YYYYMMDD/<uuid>.parquet   GA4-export-shaped rows, append only
  spend/platform=<p>/account=<a>/<date>.parquet   one file per day, replaced on reload
  markov/markov.parquet                        latest Markov result
Writes go to a temp file and are renamed, so readers never see half a file.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from attrib.domain.markov import ChannelEffect
from attrib.domain.spend import SpendRow, SpendWindow

_VALUE = pa.struct(
    [
        ("string_value", pa.string()),
        ("int_value", pa.int64()),
        ("float_value", pa.float64()),
        ("double_value", pa.float64()),
    ]
)
_S = pa.string()

EVENTS_SCHEMA = pa.schema(
    [
        ("event_date", _S),
        ("event_timestamp", pa.int64()),
        ("event_name", _S),
        ("event_params", pa.list_(pa.struct([("key", _S), ("value", _VALUE)]))),
        ("user_id", _S),
        ("user_pseudo_id", _S),
        ("privacy_info", pa.struct([("analytics_storage", _S), ("ads_storage", _S), ("uses_transient_token", _S)])),
        (
            "device",
            pa.struct(
                [
                    ("category", _S),
                    ("operating_system", _S),
                    ("web_info", pa.struct([("browser", _S), ("hostname", _S)])),
                ]
            ),
        ),
        ("geo", pa.struct([("country", _S), ("region", _S), ("city", _S)])),
        ("traffic_source", pa.struct([("name", _S), ("medium", _S), ("source", _S)])),
        (
            "collected_traffic_source",
            pa.struct(
                [
                    (f, _S)
                    for f in (
                        "manual_campaign_id",
                        "manual_campaign_name",
                        "manual_source",
                        "manual_medium",
                        "manual_term",
                        "manual_content",
                        "gclid",
                        "dclid",
                        "srsltid",
                    )
                ]
            ),
        ),
        (
            "session_traffic_source_last_click",
            pa.struct(
                [
                    (
                        "google_ads_campaign",
                        pa.struct(
                            [("customer_id", _S), ("account_name", _S), ("campaign_id", _S), ("campaign_name", _S)]
                        ),
                    )
                ]
            ),
        ),
        (
            "ecommerce",
            pa.struct(
                [("purchase_revenue", pa.float64()), ("purchase_revenue_in_usd", pa.float64()), ("transaction_id", _S)]
            ),
        ),
        ("stream_id", _S),
        ("platform", _S),
    ]
)

SPEND_SCHEMA = pa.schema(
    [
        ("platform", _S),
        ("account_id", _S),
        ("campaign_id", _S),
        ("campaign_name", _S),
        ("date", pa.date32()),
        ("currency", _S),
        ("cost", pa.decimal128(18, 6)),
        ("impressions", pa.int64()),
        ("clicks", pa.int64()),
        ("platform_conversions", pa.float64()),
        ("platform_conversion_value", pa.float64()),
        ("loaded_at", pa.timestamp("us", tz="UTC")),
    ]
)

MARKOV_SCHEMA = pa.schema(
    [
        ("channel", _S),
        ("removal_effect", pa.float64()),
        ("share", pa.float64()),
        ("conversion_probability", pa.float64()),
        ("journeys", pa.int64()),
        ("computed_at", pa.timestamp("us", tz="UTC")),
    ]
)


def _write_atomic(table: pa.Table, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)


def _safe(part: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in part)


class Lake:
    def __init__(self, root: Path) -> None:
        self.root = root

    # EventSink
    def write_events(self, rows: Sequence[dict[str, Any]]) -> None:
        by_date: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_date.setdefault(r["event_date"], []).append(r)
        for day, day_rows in by_date.items():
            table = pa.Table.from_pylist(day_rows, schema=EVENTS_SCHEMA)
            _write_atomic(table, self.root / "events" / f"event_date={day}" / f"{uuid.uuid4().hex}.parquet")

    def write_events_table(self, table: pa.Table, day: str) -> None:
        _write_atomic(
            table.cast(EVENTS_SCHEMA), self.root / "events" / f"event_date={day}" / f"{uuid.uuid4().hex}.parquet"
        )

    def compact(self, day: str) -> tuple[int, int]:
        """Merges a day's small files into one and drops duplicate event_ids. Returns (files, rows)."""
        folder = self.root / "events" / f"event_date={day}"
        files = sorted(folder.glob("*.parquet"))
        if len(files) <= 1:
            return len(files), 0
        con = duckdb.connect()
        glob = str(folder / "*.parquet").replace("\\", "/")
        table = con.sql(
            f"""
            SELECT * FROM read_parquet('{glob}')
            QUALIFY row_number() OVER (
              PARTITION BY coalesce(
                list_extract(list_filter(event_params, lambda p: p.key = 'event_id'), 1).value.string_value,
                user_pseudo_id || ':' || event_timestamp || ':' || event_name)
              ORDER BY event_timestamp) = 1
            """  # noqa: S608 - path built from our own folder name
        ).to_arrow_table()
        con.close()
        _write_atomic(table.cast(EVENTS_SCHEMA), folder / f"compacted-{uuid.uuid4().hex}.parquet")
        for f in files:
            f.unlink()
        return len(files), table.num_rows

    # SpendStore
    def replace_spend(self, window: SpendWindow, rows: Sequence[SpendRow]) -> int:
        folder = self.root / "spend" / f"platform={window.platform.value}" / f"account={_safe(window.account_id)}"
        loaded_at = datetime.now(UTC)
        by_day: dict[date, list[dict[str, Any]]] = {}
        for r in rows:
            if r.platform != window.platform or r.account_id != window.account_id:
                raise ValueError("row outside the window's platform and account")
            if not window.start <= r.date <= window.end:
                raise ValueError(f"row date {r.date} outside window")
            by_day.setdefault(r.date, []).append({**r.model_dump(mode="python"), "loaded_at": loaded_at})
        day = window.start
        while day <= window.end:
            path = folder / f"{day.isoformat()}.parquet"
            if day in by_day:
                _write_atomic(pa.Table.from_pylist(by_day[day], schema=SPEND_SCHEMA), path)
            elif path.exists():
                path.unlink()
            day += timedelta(days=1)
        return len(rows)

    # Markov output
    def write_markov(self, effects: Sequence[ChannelEffect], conversion_probability: float, journeys: int) -> None:
        now = datetime.now(UTC)
        rows = [
            {
                "channel": e.channel,
                "removal_effect": e.removal_effect,
                "share": e.share,
                "conversion_probability": conversion_probability,
                "journeys": journeys,
                "computed_at": now,
            }
            for e in effects
        ]
        _write_atomic(pa.Table.from_pylist(rows, schema=MARKOV_SCHEMA), self.root / "markov" / "markov.parquet")

    def ensure_layout(self) -> None:
        """Empty placeholder files so dbt sources resolve before the first data arrives."""
        for sub, schema in (
            ("events/event_date=00000000", EVENTS_SCHEMA),
            ("spend/platform=none/account=none", SPEND_SCHEMA),
            ("markov", MARKOV_SCHEMA),
        ):
            folder = self.root / sub
            folder.mkdir(parents=True, exist_ok=True)
            if not any(folder.glob("*.parquet")):
                name = "markov.parquet" if sub == "markov" else "empty.parquet"
                _write_atomic(schema.empty_table(), folder / name)
