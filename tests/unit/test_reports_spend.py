import threading
import time
from datetime import date

import pytest

from attrib.app.reports import ReportService
from attrib.app.spend import Account, default_range, ingest_spend, windows
from attrib.domain.spend import Platform, SpendRow


class Reader:
    def __init__(self) -> None:
        self.version = "v1"
        self.calls = 0

    def data_version(self):
        return self.version

    def query(self, name, params):
        self.calls += 1
        time.sleep(0.05)
        return [{"channel": "Email", "v": self.version}]


def test_cache_hit_and_version_invalidation():
    r = Reader()
    s = ReportService(r)
    etag1, _rows = s.get("channels", date(2026, 11, 1), date(2026, 11, 30), "linear")
    etag2, _ = s.get("channels", date(2026, 11, 1), date(2026, 11, 30), "linear")
    assert etag1 == etag2 and r.calls == 1 and s.hits == 1
    r.version = "v2"
    etag3, rows3 = s.get("channels", date(2026, 11, 1), date(2026, 11, 30), "linear")
    assert etag3 != etag1 and rows3[0]["v"] == "v2" and r.calls == 2


def test_stampede_runs_one_query():
    r = Reader()
    s = ReportService(r)
    threads = [threading.Thread(target=s.get, args=("models", date(2026, 1, 1), date(2026, 1, 31))) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert r.calls == 1


def test_unknown_report_and_model():
    s = ReportService(Reader())
    with pytest.raises(KeyError):
        s.get("nope", date(2026, 1, 1), date(2026, 1, 2))
    with pytest.raises(ValueError):
        s.get("channels", date(2026, 1, 1), date(2026, 1, 2), "made_up")


def test_windows_chunk_long_ranges():
    w = windows(Account(Platform.META_ADS, "act_1"), date(2026, 1, 1), date(2026, 3, 15))
    assert [(x.start, x.end) for x in w] == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 3, 3)),
        (date(2026, 3, 4), date(2026, 3, 15)),
    ]


def test_default_range_per_platform():
    assert default_range(Platform.GOOGLE_ADS, date(2026, 12, 14)) == (date(2026, 11, 30), date(2026, 12, 13))
    assert default_range(Platform.META_ADS, date(2026, 12, 14)) == (date(2026, 11, 16), date(2026, 12, 13))


class Source:
    platform_name = "google_ads"

    def __init__(self, fail_for=None):
        self.fail_for = fail_for

    def fetch(self, window):
        if window.account_id == self.fail_for:
            raise RuntimeError("quota")
        return [
            SpendRow(
                platform=window.platform,
                account_id=window.account_id,
                campaign_id="1",
                campaign_name="c",
                date=window.start,
                currency="EUR",
                cost=1,
                impressions=1,
                clicks=1,
                platform_conversions=0,
                platform_conversion_value=0,
            )
        ]


class Store:
    def __init__(self):
        self.calls = []

    def replace_spend(self, window, rows):
        self.calls.append(window.account_id)
        return len(rows)


def test_one_failing_account_does_not_stop_the_rest():
    store = Store()
    accounts = [Account(Platform.GOOGLE_ADS, "a"), Account(Platform.GOOGLE_ADS, "b"), Account(Platform.META_ADS, "m")]
    reports = ingest_spend({Platform.GOOGLE_ADS: Source(fail_for="a")}, store, accounts, date(2026, 12, 14))
    errors = {r.account_id: r.error for r in reports}
    assert errors["a"] == "quota" and errors["b"] is None and errors["m"] == "no source configured"
    assert store.calls == ["b"]
