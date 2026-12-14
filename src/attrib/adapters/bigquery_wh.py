"""BigQuery adapter for production: raw events, ad spend, Markov output and report reads."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from google.api_core import exceptions as gexc
from google.cloud import bigquery

from attrib.app.errors import PermanentError, RetryableError
from attrib.app.reports import QUERIES
from attrib.domain.markov import ChannelEffect, PathCount, parse_path
from attrib.domain.spend import SpendRow, SpendWindow

_PARAM = re.compile(r":(\w+)")
RETRYABLE = (
    gexc.TooManyRequests,
    gexc.ServiceUnavailable,
    gexc.InternalServerError,
    gexc.BadGateway,
    gexc.GatewayTimeout,
)


def _event_id(row: dict[str, Any]) -> str | None:
    for p in row.get("event_params") or []:
        if p["key"] == "event_id":
            return str(p["value"]["string_value"])
    return None


def _bq_type(v: Any) -> str:
    if isinstance(v, bool):
        return "BOOL"
    if isinstance(v, int):
        return "INT64"
    if isinstance(v, float):
        return "FLOAT64"
    if isinstance(v, date):
        return "DATE"
    return "STRING"


class BigQueryWarehouse:
    def __init__(
        self, client: bigquery.Client, raw_dataset: str, marts_dataset: str, intermediate_dataset: str
    ) -> None:
        self._bq = client
        self._project = client.project
        self._raw = raw_dataset
        self._marts = marts_dataset
        self._int = intermediate_dataset

    def _t(self, dataset: str, table: str) -> str:
        return f"{self._project}.{dataset}.{table}"

    # EventSink: streaming insert with insertId = event_id (best-effort dedupe); staging dedupes for sure.
    def write_events(self, rows: Sequence[dict[str, Any]]) -> None:
        try:
            errors = self._bq.insert_rows_json(
                self._t(self._raw, "events"), list(rows), row_ids=[_event_id(r) or uuid.uuid4().hex for r in rows]
            )
        except RETRYABLE as exc:
            raise RetryableError(f"bigquery insert: {type(exc).__name__}") from exc
        except gexc.GoogleAPICallError as exc:
            raise PermanentError(f"bigquery insert: {exc.message}") from exc
        if errors:
            raise PermanentError(f"bigquery insert: {json.dumps(errors)[:500]}")

    # SpendStore: load to a staging table, then delete + insert the window in one transaction.
    def replace_spend(self, window: SpendWindow, rows: Sequence[SpendRow]) -> int:
        staging = self._t(self._raw, f"_ad_spend_stage_{uuid.uuid4().hex[:12]}")
        loaded_at = datetime.now(UTC).isoformat()
        payload = [{**r.model_dump(mode="json"), "cost": str(Decimal(r.cost)), "loaded_at": loaded_at} for r in rows]
        target = self._t(self._raw, "ad_spend")
        try:
            schema = self._bq.get_table(target).schema
            job = self._bq.load_table_from_json(
                payload,
                staging,
                job_config=bigquery.LoadJobConfig(schema=schema, write_disposition="WRITE_TRUNCATE"),
            )
            job.result()
            script = f"""
                BEGIN TRANSACTION;
                DELETE FROM `{target}` WHERE platform = @platform AND account_id = @account AND date BETWEEN @start AND @end;
                INSERT INTO `{target}` SELECT * FROM `{staging}`;
                COMMIT TRANSACTION;
            """  # noqa: S608 - table names from config
            self._bq.query(
                script,
                job_config=bigquery.QueryJobConfig(
                    query_parameters=[
                        bigquery.ScalarQueryParameter("platform", "STRING", window.platform.value),
                        bigquery.ScalarQueryParameter("account", "STRING", window.account_id),
                        bigquery.ScalarQueryParameter("start", "DATE", window.start),
                        bigquery.ScalarQueryParameter("end", "DATE", window.end),
                    ]
                ),
            ).result()
        except RETRYABLE as exc:
            raise RetryableError(f"bigquery spend: {type(exc).__name__}") from exc
        finally:
            self._bq.delete_table(staging, not_found_ok=True)
        return len(rows)

    # AttributionStore
    def journey_paths(self) -> list[PathCount]:
        sql = f"""
            SELECT path, COUNTIF(converted), COUNTIF(NOT converted)
            FROM `{self._t(self._int, "int_journeys")}` GROUP BY path
        """  # noqa: S608
        return [PathCount(parse_path(r[0]), int(r[1]), int(r[2])) for r in self._bq.query(sql).result()]

    def write_markov(self, effects: Sequence[ChannelEffect], conversion_probability: float, journeys: int) -> None:
        now = datetime.now(UTC).isoformat()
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
        target = self._t(self._raw, "attribution_markov")
        self._bq.load_table_from_json(
            rows,
            target,
            job_config=bigquery.LoadJobConfig(
                schema=self._bq.get_table(target).schema, write_disposition="WRITE_TRUNCATE"
            ),
        ).result()

    # ReportReader
    def data_version(self) -> str:
        rows = list(self._bq.query(f"SELECT invocation_id FROM `{self._t(self._marts, 'meta_data_version')}`").result())  # noqa: S608
        return str(rows[0][0]) if rows else "none"

    def query(self, sql_name: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        sql = _PARAM.sub(r"@\1", QUERIES[sql_name].format(marts=f"`{self._project}.{self._marts}`"))
        used = {k: v for k, v in params.items() if f"@{k}" in sql}
        config = bigquery.QueryJobConfig(
            query_parameters=[bigquery.ScalarQueryParameter(k, _bq_type(v), v) for k, v in used.items()]
        )
        return [dict(r.items()) for r in self._bq.query(sql, job_config=config).result()]
