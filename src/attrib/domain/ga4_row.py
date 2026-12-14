"""Maps a queue message to a row shaped like the GA4 BigQuery export (events_YYYYMMDD).

Same column names and nesting as the export, a subset of its columns, so the dbt models run
unchanged on a real GA4 export and on first-party collector data.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from attrib.domain.events import EnrichedEvent, ParamValue

Row = dict[str, Any]


def param(key: str, value: ParamValue | None) -> dict[str, Any] | None:
    if value is None:
        return None
    v: dict[str, Any] = {"string_value": None, "int_value": None, "float_value": None, "double_value": None}
    if isinstance(value, bool):
        v["int_value"] = int(value)
    elif isinstance(value, int):
        v["int_value"] = value
    elif isinstance(value, float):
        v["double_value"] = value
    else:
        v["string_value"] = value
    return {"key": key, "value": v}


def _consent(granted: bool) -> str:
    return "Yes" if granted else "No"


def to_ga4_row(e: EnrichedEvent) -> Row:
    builtin: list[tuple[str, ParamValue | None]] = [
        ("event_id", e.event_id),
        ("ga_session_id", e.session_id),
        ("page_location", e.page_location),
        ("page_referrer", e.page_referrer),
        ("page_title", e.page_title),
    ]
    if e.ecommerce is not None:
        builtin += [
            ("value", e.ecommerce.value),
            ("currency", e.ecommerce.currency),
            ("transaction_id", e.ecommerce.transaction_id),
        ]
    params = [p for k, v in builtin if (p := param(k, v)) is not None]
    params += [p for k, v in sorted(e.params.items()) if (p := param(k, v)) is not None]

    t = e.traffic
    has_traffic = any((t.campaign_id, t.campaign, t.source, t.medium, t.gclid, t.dclid))
    hostname = urlsplit(e.page_location).hostname if e.page_location else None
    is_purchase = e.name == "purchase" and e.ecommerce is not None

    return {
        "event_date": datetime.fromtimestamp(e.event_ts_us / 1_000_000, UTC).strftime("%Y%m%d"),
        "event_timestamp": e.event_ts_us,
        "event_name": e.name,
        "event_params": params,
        "user_id": e.user_id,
        "user_pseudo_id": e.client_id,
        "privacy_info": {
            "analytics_storage": _consent(e.consent.analytics),
            "ads_storage": _consent(e.consent.ads),
            "uses_transient_token": "No",
        },
        "device": {
            "category": e.device_category,
            "operating_system": None,
            "web_info": {"browser": e.browser, "hostname": hostname},
        },
        "geo": {"country": None, "region": None, "city": None},
        "traffic_source": {"name": None, "medium": None, "source": None},
        "collected_traffic_source": {
            "manual_campaign_id": t.campaign_id,
            "manual_campaign_name": t.campaign,
            "manual_source": t.source,
            "manual_medium": t.medium,
            "manual_term": t.term,
            "manual_content": t.content,
            "gclid": t.gclid,
            "dclid": t.dclid,
            "srsltid": None,
        }
        if has_traffic
        else None,
        "session_traffic_source_last_click": None,
        "ecommerce": {
            "purchase_revenue": e.ecommerce.value if is_purchase and e.ecommerce else None,
            "purchase_revenue_in_usd": None,
            "transaction_id": e.ecommerce.transaction_id if e.ecommerce else None,
        }
        if e.ecommerce is not None
        else None,
        "stream_id": e.stream_id,
        "platform": "WEB",
    }
