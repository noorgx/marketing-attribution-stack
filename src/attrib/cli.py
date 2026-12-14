"""Command line: run services, the worker, the pipeline and maintenance jobs."""

from __future__ import annotations

import json
import os
import signal
import threading
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from attrib.observability import configure_logging
from attrib.settings import Settings

app = typer.Typer(no_args_is_help=True, add_completion=False)


class Service(StrEnum):
    collector = "collector"
    worker = "worker"
    reports = "reports"


def _settings() -> Settings:
    s = Settings()
    configure_logging(s.log_level)
    if s.mode == "local":
        os.environ.setdefault("ATTRIB_LAKE_DIR", str(s.lake_dir.resolve()))
        os.environ.setdefault("ATTRIB_DUCKDB_PATH", str(s.duckdb_path.resolve()))
    return s


def _echo(data: object) -> None:
    typer.echo(json.dumps(data, default=str, indent=2))


@app.command()
def serve(service: Service, host: str = "0.0.0.0", port: int = 8080, workers: int = 1) -> None:  # noqa: S104
    """Run the collector, the Pub/Sub push worker or the reports API."""
    import uvicorn

    uvicorn.run(
        f"attrib.main:{service.value}_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
        proxy_headers=False,
        access_log=False,
        timeout_graceful_shutdown=20,
    )


@app.command()
def worker(once: bool = False) -> None:
    """Local pull worker: drains the SQLite queue into the lake, GA4 and Meta."""
    from attrib.app.worker_loop import run_forever, run_once
    from attrib.container import handlers, http_client, wire

    s = _settings()
    w = wire(s)
    assert w.local_queue is not None, "the pull worker runs in local mode; production uses Pub/Sub push"
    single, batch = handlers(s, w, http_client())
    if once:
        _echo({"handled": run_once(w.local_queue, single, batch)})
        return
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    run_forever(w.local_queue, single, batch, stop)


@app.command()
def synth(
    users: Annotated[int, typer.Option(min=1)] = 20_000,
    days: Annotated[int, typer.Option(min=7, max=730)] = 90,
    seed: int = 7,
    reset: bool = True,
) -> None:
    """Write synthetic GA4-export events and ad spend to the local lake."""
    from attrib import synth as gen
    from attrib.adapters.lake import Lake

    s = _settings()
    lake = Lake(s.lake_dir)
    if reset:
        gen.reset(lake.root)
    lake.ensure_layout()
    stats = gen.generate(lake, users, days=days, seed=seed)
    _echo(stats.__dict__)


@app.command("ingest-spend")
def ingest_spend(start: date | None = None, end: date | None = None) -> None:
    """Load ad spend for every configured account (default: each platform's trailing window)."""
    from attrib.container import http_client, ingest, wire

    s = _settings()
    reports = ingest(s, wire(s), http_client(30), start, end)
    _echo([r.__dict__ for r in reports])
    if any(r.error for r in reports):
        raise typer.Exit(1)


@app.command()
def pipeline(skip_spend: bool = False) -> None:
    """Spend, dbt base models, Markov, dbt marts. The daily job."""
    from attrib.app.pipeline import dbt_runner, run_pipeline
    from attrib.container import http_client, ingest, wire

    s = _settings()
    w = wire(s)
    runner = dbt_runner(s.dbt_project_dir, s.dbt_target)
    report = run_pipeline(
        runner, w.attribution, None if skip_spend or not s.ads_accounts else (lambda: ingest(s, w, http_client(30)))
    )
    out = {
        "ok": report.ok,
        "seconds": report.seconds,
        "spend": [r.__dict__ for r in report.spend],
        "markov": None
        if report.markov is None
        else {
            "journeys": report.markov.journeys,
            "conversion_probability": round(report.markov.conversion_probability, 5),
            "shares": {e.channel: round(e.share, 4) for e in report.markov.effects},
        },
    }
    _echo(out)
    if not report.ok:
        raise typer.Exit(1)


@app.command()
def compact(days: int = 3) -> None:
    """Merge small event files of the last N days into one file per day (local lake)."""
    from attrib.adapters.lake import Lake

    s = _settings()
    lake = Lake(s.lake_dir)
    today = datetime.now(UTC).date()
    out = {}
    for i in range(days):
        day = (today - timedelta(days=i)).strftime("%Y%m%d")
        out[day] = lake.compact(day)
    _echo(out)


@app.command("dead-letters")
def dead_letters(subscription: str | None = None, requeue: bool = False) -> None:
    """List local dead letters, or move them back to the queue."""
    from attrib.container import wire

    s = _settings()
    w = wire(s)
    assert w.local_queue is not None, "local mode only; in GCP use the events-dlq subscription"
    if requeue:
        _echo({"requeued": w.local_queue.requeue_dead(subscription)})
    else:
        _echo([{"id": i, "subscription": sub, "error": e} for i, sub, e in w.local_queue.dead_letters(subscription)])


@app.command("export-tableau")
def export_tableau(out: Path = Path("dashboards/tableau/attribution.hyper")) -> None:
    """Write the marts to a Tableau .hyper extract (needs the tableau extra)."""
    from attrib.dashboards.tableau import export_hyper

    s = _settings()
    _echo(export_hyper(s.duckdb_path, out))


@app.command("looker-link")
def looker_link(project: str, dataset: str = "attrib_marts", template_report: str = "TEMPLATE_REPORT_ID") -> None:
    """Print the Looker Studio Linking API URL that copies the template onto your BigQuery marts."""
    from attrib.dashboards.looker import create_url

    typer.echo(create_url(template_report, project, dataset))


if __name__ == "__main__":
    app()
