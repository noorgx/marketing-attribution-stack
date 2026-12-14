"""Pipeline benchmark on synthetic data: synth, dbt base, Markov, dbt marts. Writes bench/results.json.

uv run python bench/bench.py --users 20000 100000 500000
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import tempfile
import time
from pathlib import Path

import duckdb

from attrib import synth
from attrib.adapters.duckdb_marts import DuckDbMarts
from attrib.adapters.lake import Lake
from attrib.app.pipeline import dbt_runner, run_pipeline
from attrib.container import LocalAttributionStore

ROOT = Path(__file__).resolve().parents[1]


def run(users: int, workdir: Path) -> dict[str, object]:
    lake = Lake(workdir / "lake")
    lake.ensure_layout()
    t = time.perf_counter()
    stats = synth.generate(lake, users, days=90, seed=3)
    synth_s = time.perf_counter() - t
    os.environ["ATTRIB_LAKE_DIR"] = str(lake.root)
    os.environ["ATTRIB_DUCKDB_PATH"] = str(workdir / "warehouse.duckdb")
    marts = DuckDbMarts(workdir / "warehouse.duckdb")
    t = time.perf_counter()
    report = run_pipeline(dbt_runner(ROOT / "dbt", "duckdb"), LocalAttributionStore(marts, lake))
    total = time.perf_counter() - t
    con = duckdb.connect(str(workdir / "warehouse.duckdb"), read_only=True)
    rows = con.execute("select count(*) from main_marts.fct_attribution").fetchone()[0]
    con.close()
    return {
        "users": users,
        "events": stats.events,
        "sessions": stats.sessions,
        "conversions": stats.purchases,
        "attribution_rows": rows,
        "ok": report.ok,
        "synth_seconds": round(synth_s, 1),
        "pipeline_seconds": round(total, 1),
        "steps": report.seconds,
        "markov_journeys": report.markov.journeys if report.markov else 0,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--users", type=int, nargs="+", default=[20_000, 100_000])
    p.add_argument("--out", type=Path, default=ROOT / "bench" / "results.json")
    args = p.parse_args()
    results = []
    for n in args.users:
        with tempfile.TemporaryDirectory() as d:
            r = run(n, Path(d))
            print(json.dumps(r))
            results.append(r)
    machine = {"cpu_count": os.cpu_count(), "platform": platform.platform(), "python": platform.python_version()}
    args.out.write_text(json.dumps({"machine": machine, "runs": results}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
