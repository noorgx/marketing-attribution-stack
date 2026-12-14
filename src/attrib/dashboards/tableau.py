"""Writes the marts to a Tableau Hyper extract for the leadership workbook."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

TABLES = ("fct_channel_daily", "fct_cac_monthly", "rpt_model_comparison", "rpt_markov_effects", "dim_campaign")


def _sql_type(duck_type: str) -> Any:
    from tableauhyperapi import SqlType

    t = duck_type.upper()
    if t in ("DOUBLE", "FLOAT", "REAL") or t.startswith("DECIMAL"):
        return SqlType.double()
    if t in ("BIGINT", "INTEGER", "HUGEINT", "SMALLINT", "UBIGINT"):
        return SqlType.big_int()
    if t == "BOOLEAN":
        return SqlType.bool()
    if t == "DATE":
        return SqlType.date()
    if t.startswith("TIMESTAMP"):
        return SqlType.timestamp_tz() if "TIME ZONE" in t else SqlType.timestamp()
    return SqlType.text()


def export_hyper(duckdb_path: Path, out: Path, schema: str = "main_marts") -> dict[str, int]:
    from tableauhyperapi import (
        NOT_NULLABLE,
        NULLABLE,
        Connection,
        CreateMode,
        HyperProcess,
        Inserter,
        TableDefinition,
        TableName,
        Telemetry,
    )

    out.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    src = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        with (
            HyperProcess(telemetry=Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hyper,
            Connection(endpoint=hyper.endpoint, database=str(out), create_mode=CreateMode.CREATE_AND_REPLACE) as con,
        ):
            con.catalog.create_schema("Extract")
            for table in TABLES:
                cols = src.execute(
                    "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                    "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
                    [schema, table],
                ).fetchall()
                definition = TableDefinition(
                    TableName("Extract", table),
                    [
                        TableDefinition.Column(name, _sql_type(dtype), NULLABLE if nullable == "YES" else NOT_NULLABLE)
                        for name, dtype, nullable in cols
                    ],
                )
                con.catalog.create_table(definition)
                rows = src.execute(f'SELECT * FROM {schema}."{table}"').fetchall()  # noqa: S608 - fixed table list
                with Inserter(con, definition) as inserter:
                    inserter.add_rows(rows)
                    inserter.execute()
                counts[table] = len(rows)
    finally:
        src.close()
    return counts
