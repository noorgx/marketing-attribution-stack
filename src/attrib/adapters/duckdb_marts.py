"""Reads the dbt-built marts in the local DuckDB file. Read-only connections, opened per call,
so dbt can rebuild the file between calls."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import duckdb

from attrib.app.errors import RetryableError
from attrib.app.reports import QUERIES
from attrib.domain.markov import PathCount, parse_path

_PARAM = re.compile(r":(\w+)")


class DuckDbMarts:
    def __init__(self, path: Path, schema: str = "main_marts") -> None:
        self._path = path
        self._schema = schema

    def _con(self) -> duckdb.DuckDBPyConnection:
        try:
            return duckdb.connect(str(self._path), read_only=True)
        except duckdb.IOException as exc:  # the pipeline holds the write lock during a dbt build
            raise RetryableError("warehouse busy: a build is running") from exc

    def data_version(self) -> str:
        con = self._con()
        try:
            row = con.execute(f"SELECT invocation_id FROM {self._schema}.meta_data_version").fetchone()  # noqa: S608
        finally:
            con.close()
        return str(row[0]) if row else "none"

    def query(self, sql_name: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        sql = _PARAM.sub(r"$\1", QUERIES[sql_name].format(marts=self._schema))
        con = self._con()
        try:
            cur = con.execute(sql, {k: v for k, v in params.items() if f"${k}" in sql})
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
        finally:
            con.close()

    def journey_paths(self) -> list[PathCount]:
        con = self._con()
        try:
            rows = con.execute(
                f"""
                SELECT path, sum(CASE WHEN converted THEN 1 ELSE 0 END), sum(CASE WHEN converted THEN 0 ELSE 1 END)
                FROM {self._schema.replace("marts", "intermediate")}.int_journeys
                GROUP BY path
                """  # noqa: S608 - schema from config
            ).fetchall()
        finally:
            con.close()
        return [PathCount(parse_path(r[0]), int(r[1]), int(r[2])) for r in rows]
