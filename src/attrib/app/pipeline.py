"""Daily pipeline: spend, dbt (up to journeys), Markov, dbt (attribution marts)."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import structlog

from attrib.app.spend import LoadReport
from attrib.domain.markov import MarkovResult, markov_attribution
from attrib.ports import AttributionStore

log = structlog.get_logger()

DbtRun = Callable[[list[str]], bool]
MARKOV_TAG = "tag:needs_markov+"


@dataclass
class PipelineReport:
    spend: list[LoadReport] = field(default_factory=list)
    markov: MarkovResult | None = None
    seconds: dict[str, float] = field(default_factory=dict)
    ok: bool = True


def dbt_runner(project_dir: Path, target: str) -> DbtRun:
    """Runs dbt in a child process, so its DuckDB connection is closed before the Markov step reads."""

    def run(args: list[str]) -> bool:
        cmd = [
            sys.executable,
            "-c",
            "from dbt.cli.main import cli; cli()",
            *args,
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
            "--target",
            target,
        ]
        return subprocess.run(cmd, check=False).returncode == 0  # noqa: S603 - fixed argv

    return run


def run_pipeline(
    dbt: DbtRun, store: AttributionStore, ingest: Callable[[], list[LoadReport]] | None = None
) -> PipelineReport:
    report = PipelineReport()

    def timed(name: str, fn: Callable[[], bool]) -> bool:
        t = time.perf_counter()
        ok = fn()
        report.seconds[name] = round(time.perf_counter() - t, 2)
        log.info("pipeline_step", step=name, ok=ok, seconds=report.seconds[name])
        return ok

    if ingest is not None:

        def spend() -> bool:
            report.spend = ingest()
            return all(r.error is None for r in report.spend)

        # A failed account is reported but does not block attribution on the data already loaded.
        timed("spend", spend)

    if not timed("dbt_base", lambda: dbt(["build", "--exclude", MARKOV_TAG])):
        report.ok = False
        return report

    def markov() -> bool:
        result = markov_attribution(store.journey_paths())
        store.write_markov(result.effects, result.conversion_probability, result.journeys)
        report.markov = result
        return True

    timed("markov", markov)
    report.ok = timed("dbt_marts", lambda: dbt(["build", "--select", MARKOV_TAG]))
    return report
