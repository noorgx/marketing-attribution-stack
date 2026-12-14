import pyarrow as pa

from attrib.adapters.lake import EVENTS_SCHEMA
from attrib.domain.ga4_row import param, to_ga4_row
from tests.factories import enriched


def test_param_typing():
    assert param("a", True)["value"]["int_value"] == 1
    assert param("a", 3)["value"]["int_value"] == 3
    assert param("a", 2.5)["value"]["double_value"] == 2.5
    assert param("a", "x")["value"]["string_value"] == "x"
    assert param("a", None) is None


def test_row_matches_arrow_schema_and_ga4_shape():
    e = enriched(
        name="purchase", ecommerce={"value": 99.5, "currency": "EUR", "transaction_id": "T1"}, params={"coupon": "X"}
    )
    row = to_ga4_row(e)
    table = pa.Table.from_pylist([row], schema=EVENTS_SCHEMA)
    assert table.num_rows == 1
    keys = [p["key"] for p in row["event_params"]]
    assert keys[:2] == ["event_id", "ga_session_id"] and "coupon" in keys and "transaction_id" in keys
    assert row["ecommerce"]["purchase_revenue"] == 99.5
    assert row["collected_traffic_source"]["manual_source"] == "facebook"
    assert row["event_date"] == "20261130"
    assert row["privacy_info"]["ads_storage"] == "Yes"


def test_no_traffic_struct_without_campaign_data():
    row = to_ga4_row(enriched(page_location="https://shop.example.com/p/1"))
    assert row["collected_traffic_source"] is None
    assert row["ecommerce"] is None
