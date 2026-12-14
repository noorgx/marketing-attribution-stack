from datetime import date

import pytest
from google.api_core import exceptions as gexc
from google.cloud.bigquery import Row, SchemaField

from attrib.adapters.bigquery_wh import BigQueryWarehouse
from attrib.app.errors import PermanentError, RetryableError
from attrib.domain.ga4_row import to_ga4_row
from attrib.domain.spend import Platform, SpendRow, SpendWindow
from tests.factories import enriched


class Job:
    def __init__(self, rows=None):
        self.rows = rows or []

    def result(self):
        return self.rows


class Table:
    schema = (SchemaField("platform", "STRING"),)


class FakeBq:
    project = "p"

    def __init__(self, insert_error=None, insert_result=None):
        self.insert_error = insert_error
        self.insert_result = insert_result or []
        self.calls = []

    def insert_rows_json(self, table, rows, row_ids):
        self.calls.append(("insert", table, row_ids))
        if self.insert_error:
            raise self.insert_error
        return self.insert_result

    def get_table(self, name):
        return Table()

    def load_table_from_json(self, rows, table, job_config):
        self.calls.append(("load", table, len(rows)))
        return Job()

    def query(self, sql, job_config=None):
        params = {p.name: p.value for p in (job_config.query_parameters if job_config else [])}
        self.calls.append(("query", sql, params))
        return Job([Row(("a > b", 3, 1), {"path": 0, "conv": 1, "nulls": 2})])

    def delete_table(self, name, not_found_ok):
        self.calls.append(("delete", name))


def wh(bq):
    return BigQueryWarehouse(bq, "raw", "marts", "intermediate")


def test_insert_uses_event_id_as_insert_id():
    bq = FakeBq()
    wh(bq).write_events([to_ga4_row(enriched())])
    assert bq.calls[0] == ("insert", "p.raw.events", ["evt-00000001"])


@pytest.mark.parametrize(
    ("error", "kind"), [(gexc.ServiceUnavailable("x"), RetryableError), (gexc.BadRequest("x"), PermanentError)]
)
def test_insert_error_mapping(error, kind):
    with pytest.raises(kind):
        wh(FakeBq(insert_error=error)).write_events([to_ga4_row(enriched())])


def test_row_level_errors_are_permanent():
    with pytest.raises(PermanentError):
        wh(FakeBq(insert_result=[{"index": 0, "errors": ["bad"]}])).write_events([to_ga4_row(enriched())])


def test_replace_spend_loads_then_swaps_window_in_a_transaction():
    bq = FakeBq()
    w = SpendWindow(platform=Platform.META_ADS, account_id="act_1", start=date(2026, 11, 1), end=date(2026, 11, 3))
    row = SpendRow(
        platform=Platform.META_ADS,
        account_id="act_1",
        campaign_id="c",
        campaign_name="n",
        date=date(2026, 11, 2),
        currency="USD",
        cost="1.5",
        impressions=1,
        clicks=1,
        platform_conversions=0,
        platform_conversion_value=0,
    )
    assert wh(bq).replace_spend(w, [row]) == 1
    kinds = [c[0] for c in bq.calls]
    assert kinds == ["load", "query", "delete"]
    sql, params = bq.calls[1][1], bq.calls[1][2]
    assert "BEGIN TRANSACTION" in sql and "DELETE FROM `p.raw.ad_spend`" in sql and "COMMIT TRANSACTION" in sql
    assert params == {"platform": "meta_ads", "account": "act_1", "start": date(2026, 11, 1), "end": date(2026, 11, 3)}


def test_report_query_uses_named_parameters():
    bq = FakeBq()
    wh(bq).query("channels", {"start": date(2026, 1, 1), "end": date(2026, 1, 31), "model": "linear"})
    sql, params = bq.calls[0][1], bq.calls[0][2]
    assert "@model" in sql and "`p.marts`.fct_channel_daily" in sql and params["model"] == "linear"


def test_journey_paths_parsed():
    paths = wh(FakeBq()).journey_paths()
    assert paths[0].path == ("a", "b") and paths[0].conversions == 3
