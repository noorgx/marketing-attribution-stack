"""dbt on DuckDB over the Parquet lake: synthetic data, the end-to-end tracking path, and a cross-check
of every SQL credit against the Python reference models."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from attrib import synth
from attrib.adapters.duckdb_marts import DuckDbMarts
from attrib.adapters.lake import Lake
from attrib.app.pipeline import dbt_runner, run_pipeline
from attrib.app.reports import ReportService
from attrib.container import LocalAttributionStore
from attrib.domain.attribution import Model, Touch, credits
from attrib.domain.spend import Platform, SpendRow, SpendWindow

pytestmark = pytest.mark.integration
DBT = Path(__file__).resolve().parents[2] / "dbt"


def run_all(tmp: Path, monkeypatch) -> tuple[Lake, DuckDbMarts, object]:
    lake, db = Lake(tmp / "lake"), tmp / "warehouse.duckdb"
    monkeypatch.setenv("ATTRIB_LAKE_DIR", str(lake.root))
    monkeypatch.setenv("ATTRIB_DUCKDB_PATH", str(db))
    marts = DuckDbMarts(db)
    report = run_pipeline(dbt_runner(DBT, "duckdb"), LocalAttributionStore(marts, lake))
    assert report.ok, report
    return lake, marts, report


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("synth")
    lake = Lake(tmp / "lake")
    lake.ensure_layout()
    stats = synth.generate(lake, 3000, days=60, seed=11)
    mp = pytest.MonkeyPatch()
    try:
        _, marts, report = run_all(tmp, mp)
    finally:
        mp.undo()
    return stats, tmp / "warehouse.duckdb", marts, report


def test_every_model_conserves_conversions_and_revenue(built):
    stats, db, _, _ = built
    con = duckdb.connect(str(db), read_only=True)
    rows = con.execute(
        "select model, sum(conversions), sum(revenue) from main_marts.fct_channel_daily group by model"
    ).fetchall()
    assert len(rows) == 7
    for model, conv, rev in rows:
        assert conv == pytest.approx(stats.purchases, abs=1e-3), model
        assert rev == pytest.approx(stats.revenue, rel=1e-6), model
    new = con.execute("select count(*) from main_intermediate.int_conversions where is_new_customer").fetchone()[0]
    assert new <= stats.first_purchases  # stitching can only merge people, never split them


def test_sql_credits_equal_python_reference(built):
    _, db, _, _ = built
    con = duckdb.connect(str(db), read_only=True)
    touches = defaultdict(list)
    for cid, idx, channel, days in con.execute(
        "select conversion_id, touch_index, channel, days_before from main_intermediate.int_touchpoints order by 1, 2"
    ).fetchall():
        touches[cid].append((idx, Touch(channel, days)))
    sql = defaultdict(float)
    for cid, idx, model, credit in con.execute(
        "select conversion_id, touch_index, model, credit from main_intermediate.int_attribution_rules"
    ).fetchall():
        sql[(cid, idx, model)] = credit
    checked = 0
    for cid, items in touches.items():
        path = [t for _, t in items]
        for model in Model:
            for (idx, _), expected in zip(items, credits(model, path), strict=True):
                assert sql.get((cid, idx, model.value), 0.0) == pytest.approx(expected, abs=1e-7), (cid, idx, model)
                checked += 1
    assert checked > 1000


def test_markov_ranks_channels_like_the_generator(built):
    _, _, _, report = built
    shares = {e.channel: e.share for e in report.markov.effects}
    assert shares["Paid Search"] > shares["Organic Social"]
    assert shares["Paid Search"] > shares["Referral"]
    assert sum(shares.values()) == pytest.approx(1.0)


def test_spend_lands_on_paid_channels_with_plausible_roas(built):
    _, db, _, _ = built
    con = duckdb.connect(str(db), read_only=True)
    rows = dict(
        con.execute(
            "select channel, sum(revenue) / nullif(sum(spend), 0) from main_marts.fct_channel_daily "
            "where model = 'linear' and spend > 0 group by channel"
        ).fetchall()
    )
    assert set(rows) == {"Paid Search", "Paid Social"}
    assert all(0.5 < v < 20 for v in rows.values())


def test_reports_service_on_real_marts(built):
    _, _, marts, _ = built
    from attrib.http.reports import create_app

    key = "r" * 30
    c = TestClient(create_app(ReportService(marts), [key]))
    r = c.get("/v1/reports/channels?start=2026-10-01&end=2026-11-30&model=markov", headers={"x-api-key": key})
    assert r.status_code == 200
    channels = {row["channel"]: row for row in r.json()["rows"]}
    assert channels["Paid Search"]["spend"] > 0 and channels["Paid Search"]["roas"] > 0
    assert len(marts.data_version()) == 36


def test_tableau_extract(built, tmp_path):
    pytest.importorskip("tableauhyperapi")
    from attrib.dashboards.tableau import export_hyper

    _, db, _, _ = built
    counts = export_hyper(db, tmp_path / "a.hyper")
    assert counts["fct_channel_daily"] > 0 and counts["rpt_markov_effects"] == 7


def test_end_to_end_collector_to_attribution(tmp_path, monkeypatch):
    """A scripted journey through the real collector, local queue, worker and dbt."""
    from attrib.adapters.local_queue import LocalQueue
    from attrib.app.collect import Collector
    from attrib.app.deliver import warehouse_batch_handler
    from attrib.app.worker_loop import run_once
    from attrib.domain.enrich import Stream
    from attrib.http.collector import create_app

    lake = Lake(tmp_path / "lake")
    lake.ensure_layout()
    q = LocalQueue(tmp_path / "q.db", ("warehouse",))
    client = TestClient(create_app(Collector(q), {"pk": Stream("web")}, []))
    consent = {"analytics_storage": "granted"}
    base = 1_795_000_000_000  # ms, 2026-11-18
    journey = [
        (0, "https://shop.example.com/?utm_source=facebook&utm_medium=paid_social&utm_id=777", None),
        (3 * 86400_000, "https://shop.example.com/?utm_source=newsletter&utm_medium=email", None),
        (5 * 86400_000, "https://shop.example.com/", None),
    ]
    events = []
    for i, (offset, url, _) in enumerate(journey):
        sid = (base + offset) // 1000
        events.append(
            {
                "event_id": f"e2e-sess-{i:04d}",
                "name": "page_view",
                "client_id": "c.1",
                "session_id": sid,
                "timestamp_ms": base + offset,
                "page_location": url,
                "consent": consent,
            }
        )
    sid = (base + journey[-1][0]) // 1000
    events.append(
        {
            "event_id": "e2e-purchase-1",
            "name": "purchase",
            "client_id": "c.1",
            "session_id": sid,
            "timestamp_ms": base + journey[-1][0] + 60_000,
            "page_location": "https://shop.example.com/done",
            "ecommerce": {"value": 120.0, "currency": "EUR", "transaction_id": "T-E2E"},
            "consent": consent,
        }
    )
    # Each event is posted when it happens; the collector clamps timestamps older than 72 hours.
    accepted = 0
    for ev in events:
        monkeypatch.setattr("time.time_ns", lambda ts=ev["timestamp_ms"]: (ts + 500) * 1_000_000)
        r = client.post("/v1/events?k=pk", json={"events": [ev]})
        assert r.status_code == 202
        accepted += r.json()["accepted"]
    assert accepted == 4
    assert client.post("/v1/events?k=pk", json={"events": events[:1]}).json()["duplicates"] == 1
    assert run_once(q, {}, {"warehouse": warehouse_batch_handler(lake, q)}) == 4
    lake.replace_spend(
        SpendWindow(platform=Platform.META_ADS, account_id="act_1", start=date(2026, 11, 18), end=date(2026, 11, 18)),
        [
            SpendRow(
                platform=Platform.META_ADS,
                account_id="act_1",
                campaign_id="777",
                campaign_name="Prospecting",
                date=date(2026, 11, 18),
                currency="USD",
                cost=50,
                impressions=5000,
                clicks=80,
                platform_conversions=1,
                platform_conversion_value=120,
            )
        ],
    )
    run_all(tmp_path, monkeypatch)
    con = duckdb.connect(str(tmp_path / "warehouse.duckdb"), read_only=True)
    got = dict(
        ((m, ch), round(c, 6))
        for m, ch, c in con.execute("select model, channel, credit from main_marts.fct_attribution").fetchall()
    )
    assert got[("first_touch", "Paid Social")] == 1.0
    assert got[("last_touch", "Direct")] == 1.0
    assert got[("last_non_direct", "Email")] == 1.0
    assert got[("position_based", "Email")] == pytest.approx(0.2)
    spend = con.execute(
        "select sum(spend), sum(revenue) from main_marts.fct_channel_daily where model = 'first_touch' and campaign_id = '777'"
    ).fetchone()
    assert spend == (pytest.approx(46.0), pytest.approx(120.0))  # 50 USD at 0.92


def test_compaction_dedupes(tmp_path):
    from attrib.domain.ga4_row import to_ga4_row
    from tests.factories import enriched

    lake = Lake(tmp_path)
    row = to_ga4_row(enriched())
    lake.write_events([row])
    lake.write_events([row])
    lake.write_events([to_ga4_row(enriched(event_id="evt-00000002"))])
    assert lake.compact("20261130") == (3, 2)
    assert len(list((tmp_path / "events" / "event_date=20261130").glob("*.parquet"))) == 1


def test_replace_spend_drops_days_missing_from_reload(tmp_path):
    lake = Lake(tmp_path)
    w = SpendWindow(platform=Platform.GOOGLE_ADS, account_id="1", start=date(2026, 11, 1), end=date(2026, 11, 2))

    def row(d):
        return SpendRow(
            platform=Platform.GOOGLE_ADS,
            account_id="1",
            campaign_id="c",
            campaign_name="n",
            date=d,
            currency="EUR",
            cost=1,
            impressions=1,
            clicks=1,
            platform_conversions=0,
            platform_conversion_value=0,
        )

    lake.replace_spend(w, [row(date(2026, 11, 1)), row(date(2026, 11, 2))])
    lake.replace_spend(w, [row(date(2026, 11, 1))])
    files = sorted(p.name for p in (tmp_path / "spend/platform=google_ads/account=1").glob("*.parquet"))
    assert files == ["2026-11-01.parquet"]
    with pytest.raises(ValueError):
        lake.replace_spend(w, [row(date(2026, 11, 5))])
