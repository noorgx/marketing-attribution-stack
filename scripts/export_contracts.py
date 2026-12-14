"""Writes every contract from code, so they cannot drift: CI fails if a regenerated file differs.

contracts/openapi-collector.json, openapi-worker.json, openapi-reports.json  (FastAPI)
contracts/enriched-event.schema.json                                       (queue message, used by asyncapi.yaml)
deploy/terraform/schemas/*.json                                            (BigQuery tables, from the Arrow schemas)
"""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa

from attrib.adapters.lake import EVENTS_SCHEMA, MARKOV_SCHEMA, SPEND_SCHEMA
from attrib.app.collect import Collector
from attrib.app.reports import ReportService
from attrib.domain.events import EnrichedEvent
from attrib.http import collector, reports, worker

ROOT = Path(__file__).resolve().parents[1]


class _Null:
    def publish(self, events: object) -> None: ...

    def data_version(self) -> str:
        return "x"

    def query(self, *_: object) -> list[dict[str, object]]:
        return []


def _bq_field(field: pa.Field) -> dict[str, object]:
    t = field.type
    mode = "NULLABLE"
    if pa.types.is_list(t):
        mode, t = "REPEATED", t.value_type
    out: dict[str, object] = {"name": field.name, "mode": mode}
    if pa.types.is_struct(t):
        out["type"] = "RECORD"
        out["fields"] = [_bq_field(t.field(i)) for i in range(t.num_fields)]
    elif pa.types.is_int64(t):
        out["type"] = "INTEGER"
    elif pa.types.is_floating(t):
        out["type"] = "FLOAT"
    elif pa.types.is_decimal(t):
        out["type"] = "NUMERIC"
    elif pa.types.is_date(t):
        out["type"] = "DATE"
    elif pa.types.is_timestamp(t):
        out["type"] = "TIMESTAMP"
    elif pa.types.is_boolean(t):
        out["type"] = "BOOLEAN"
    else:
        out["type"] = "STRING"
    return out


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    write(ROOT / "contracts/openapi-collector.json", collector.create_app(Collector(_Null()), {}, []).openapi())
    write(ROOT / "contracts/openapi-worker.json", worker.create_app({}).openapi())
    write(ROOT / "contracts/openapi-reports.json", reports.create_app(ReportService(_Null()), []).openapi())
    write(ROOT / "contracts/enriched-event.schema.json", EnrichedEvent.model_json_schema())
    for name, schema in (("events", EVENTS_SCHEMA), ("ad_spend", SPEND_SCHEMA), ("attribution_markov", MARKOV_SCHEMA)):
        write(ROOT / f"deploy/terraform/schemas/{name}.json", [_bq_field(schema.field(i)) for i in range(len(schema))])


if __name__ == "__main__":
    main()
