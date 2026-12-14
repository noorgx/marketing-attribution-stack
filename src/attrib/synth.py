"""Synthetic GA4-export events and ad spend with known channel effects.

Each channel has a set lift on purchase odds, so tests can check that attribution ranks channels the way
the data was generated. Spend follows the paid sessions, so ROAS and CAC come out in a plausible range.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from attrib.adapters.lake import Lake
from attrib.domain.spend import Platform, SpendRow, SpendWindow

HOST = "https://shop.example.com"
CHANNELS = ("Paid Search", "Paid Social", "Organic Search", "Organic Social", "Email", "Referral", "Direct")
FIRST_MIX = (0.22, 0.28, 0.20, 0.10, 0.02, 0.08, 0.10)
NEXT_MIX = (0.15, 0.15, 0.15, 0.05, 0.15, 0.05, 0.30)
LIFT = {
    "Paid Search": 0.9,
    "Email": 0.8,
    "Organic Search": 0.6,
    "Paid Social": 0.5,
    "Referral": 0.4,
    "Organic Social": 0.2,
    "Direct": 0.1,
}
BASE_LOGIT = -4.4

GOOGLE_ACCOUNT = "1234567890"
META_ACCOUNT = "act_9876543210"
GOOGLE_CAMPAIGNS = (
    ("21474830011", "Search | Brand"),
    ("21474830012", "Search | Generic"),
    ("21474830013", "Search | Competitor"),
)
META_CAMPAIGNS = (
    ("120210000000000001", "Prospecting | Broad"),
    ("120210000000000002", "Prospecting | Lookalike"),
    ("120210000000000003", "Retargeting | 30d"),
)
CPC = {"google": 1.15, "meta": 0.55}
CTR = {"google": 0.06, "meta": 0.012}


@dataclass
class SynthStats:
    users: int = 0
    sessions: int = 0
    events: int = 0
    purchases: int = 0
    revenue: float = 0.0
    first_purchases: int = 0
    by_channel_sessions: dict[str, int] = field(default_factory=dict)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _landing(channel: str, rnd: random.Random) -> tuple[str, str | None, dict[str, str | None], tuple[str, str] | None]:
    """Returns page_location, page_referrer, collected traffic fields, google ads campaign."""
    fields: dict[str, str | None]
    empty: dict[str, str | None] = {}
    if channel == "Paid Search":
        cid, cname = rnd.choice(GOOGLE_CAMPAIGNS)
        gclid = f"Cj0K{rnd.getrandbits(48):x}"
        fields = {"manual_campaign_id": cid, "gclid": gclid}
        return f"{HOST}/?gclid={gclid}&utm_id={cid}", "https://www.google.com/", fields, (cid, cname)
    if channel == "Paid Social":
        cid, cname = rnd.choice(META_CAMPAIGNS)
        fbclid = f"IwAR{rnd.getrandbits(48):x}"
        url = f"{HOST}/?utm_source=facebook&utm_medium=paid_social&utm_campaign={cname.replace(' ', '')}&utm_id={cid}&fbclid={fbclid}"
        fields = {
            "manual_campaign_id": cid,
            "manual_campaign_name": cname,
            "manual_source": "facebook",
            "manual_medium": "paid_social",
        }
        return url, "https://m.facebook.com/", fields, None
    if channel == "Email":
        fields = {"manual_campaign_name": "weekly", "manual_source": "newsletter", "manual_medium": "email"}
        return f"{HOST}/?utm_source=newsletter&utm_medium=email&utm_campaign=weekly", None, fields, None
    if channel == "Organic Search":
        return (
            f"{HOST}/",
            rnd.choice(("https://www.google.com/", "https://www.bing.com/", "https://duckduckgo.com/")),
            empty,
            None,
        )
    if channel == "Organic Social":
        return f"{HOST}/", rnd.choice(("https://l.instagram.com/", "https://www.linkedin.com/")), empty, None
    if channel == "Referral":
        return f"{HOST}/", "https://blog.partner-example.org/best-picks", empty, None
    return f"{HOST}/", None, empty, None


def generate(lake: Lake, users: int, days: int = 90, seed: int = 7, end: date | None = None) -> SynthStats:
    rnd = random.Random(seed)  # noqa: S311 - synthetic data, not security
    end_day = end or date(2026, 11, 30)
    start_dt = datetime(end_day.year, end_day.month, end_day.day, tzinfo=UTC) - timedelta(days=days - 1)
    horizon = start_dt + timedelta(days=days)
    cols: dict[str, list[Any]] = defaultdict(list)
    stats = SynthStats()
    paid_clicks: dict[tuple[str, str, date], int] = defaultdict(int)
    channel_sessions: dict[str, int] = defaultdict(int)
    tx = 0
    ev = 0

    def add(
        ts: datetime,
        name: str,
        user_id: str | None,
        pseudo: str,
        sid: int,
        loc: str,
        ref: str | None,
        cts: dict[str, str | None],
        gads: tuple[str, str] | None,
        device: str,
        value: float | None = None,
        txid: str | None = None,
    ) -> None:
        nonlocal ev
        ev += 1
        cols["event_date"].append(ts.strftime("%Y%m%d"))
        cols["event_timestamp"].append(int(ts.timestamp() * 1_000_000))
        cols["event_name"].append(name)
        cols["user_id"].append(user_id)
        cols["user_pseudo_id"].append(pseudo)
        cols["ga_session_id"].append(sid)
        cols["event_id"].append(f"e{seed}x{ev:010d}")
        cols["page_location"].append(loc)
        cols["page_referrer"].append(ref)
        cols["value"].append(value)
        cols["currency"].append("EUR" if value is not None else None)
        cols["transaction_id"].append(txid)
        for f in ("manual_campaign_id", "manual_campaign_name", "manual_source", "manual_medium", "gclid"):
            cols[f"cts_{f}"].append(cts.get(f))
        cols["gads_campaign_id"].append(gads[0] if gads else None)
        cols["gads_campaign_name"].append(gads[1] if gads else None)
        cols["device_category"].append(device)

    for u in range(users):
        stats.users += 1
        devices = [f"{rnd.randrange(10**9, 10**10)}.{rnd.randrange(10**9, 10**10)}"]
        uid_name = f"u{seed}-{u}" if rnd.random() < 0.4 else None
        logged_in = False
        seen: set[str] = set()
        bought = False
        n_sessions = min(12, 1 + int(rnd.expovariate(0.8)))
        t = start_dt + timedelta(seconds=rnd.uniform(0, days * 86400 * 0.9))
        for s in range(n_sessions):
            if t >= horizon:
                break
            if s > 0 and uid_name and logged_in and rnd.random() < 0.15 and len(devices) == 1:
                devices.append(f"{rnd.randrange(10**9, 10**10)}.{rnd.randrange(10**9, 10**10)}")
            pseudo = devices[-1] if logged_in and len(devices) > 1 and rnd.random() < 0.5 else devices[0]
            device = "mobile" if pseudo != devices[0] or rnd.random() < 0.55 else "desktop"
            channel = rnd.choices(CHANNELS, FIRST_MIX if s == 0 else NEXT_MIX)[0]
            seen.add(channel)
            stats.sessions += 1
            channel_sessions[channel] += 1
            sid = int(t.timestamp())
            loc, ref, cts, gads = _landing(channel, rnd)
            if channel == "Paid Search" and cts.get("manual_campaign_id"):
                paid_clicks[("google", str(cts["manual_campaign_id"]), t.date())] += 1
            if channel == "Paid Social" and cts.get("manual_campaign_id"):
                paid_clicks[("meta", str(cts["manual_campaign_id"]), t.date())] += 1
            uid = uid_name if logged_in else None
            add(t, "session_start", uid, pseudo, sid, loc, ref, cts, gads, device)
            add(t, "page_view", uid, pseudo, sid, loc, ref, cts, gads, device)
            cur = t
            for _ in range(rnd.randint(0, 5)):
                cur += timedelta(seconds=rnd.uniform(5, 120))
                add(cur, "page_view", uid, pseudo, sid, f"{HOST}/p/{rnd.randint(1, 400)}", f"{HOST}/", {}, gads, device)
            p = _sigmoid(BASE_LOGIT + sum(LIFT[c] for c in seen) + 0.15 * min(s, 4))
            if rnd.random() < p:
                cur += timedelta(seconds=rnd.uniform(20, 300))
                add(cur, "add_to_cart", uid, pseudo, sid, f"{HOST}/cart", f"{HOST}/", {}, gads, device)
                cur += timedelta(seconds=rnd.uniform(20, 300))
                if uid_name:
                    logged_in = True
                    uid = uid_name
                tx += 1
                value = round(rnd.lognormvariate(4.2, 0.5), 2)
                add(
                    cur,
                    "purchase",
                    uid,
                    pseudo,
                    sid,
                    f"{HOST}/checkout/done",
                    f"{HOST}/cart",
                    {},
                    gads,
                    device,
                    value,
                    f"T{seed}-{tx}",
                )
                stats.purchases += 1
                stats.revenue += value
                if not bought:
                    stats.first_purchases += 1
                    bought = True
            t = cur + timedelta(days=rnd.expovariate(1 / 4.0), seconds=rnd.uniform(60, 3600))
    stats.events = ev
    stats.by_channel_sessions = dict(channel_sessions)
    _write_events(lake, cols)
    _write_spend(lake, paid_clicks, start_dt.date(), end_day, rnd)
    return stats


def _write_events(lake: Lake, cols: dict[str, list[Any]]) -> None:
    if not cols:
        return
    flat = pa.table({k: pa.array(v) for k, v in cols.items()})
    (lake.root / "events").mkdir(parents=True, exist_ok=True)
    out = (lake.root / "events").as_posix()
    con = duckdb.connect()
    con.register("flat", flat)

    def p(key: str, expr: str, kind: str) -> str:
        vals = {
            "string_value": "NULL::VARCHAR",
            "int_value": "NULL::BIGINT",
            "float_value": "NULL::DOUBLE",
            "double_value": "NULL::DOUBLE",
        }
        vals[kind] = f"{expr}::{ {'string_value': 'VARCHAR', 'int_value': 'BIGINT', 'double_value': 'DOUBLE'}[kind] }"
        inner = ", ".join(f"{k}: {v}" for k, v in vals.items())
        return f"CASE WHEN {expr} IS NULL THEN NULL ELSE {{key: '{key}', value: {{{inner}}}}} END"

    params = ", ".join(
        [
            p("event_id", "event_id", "string_value"),
            p("ga_session_id", "ga_session_id", "int_value"),
            p("page_location", "page_location", "string_value"),
            p("page_referrer", "page_referrer", "string_value"),
            p("value", "value", "double_value"),
            p("currency", "currency", "string_value"),
            p("transaction_id", "transaction_id", "string_value"),
        ]
    )
    con.execute(
        f"""
        COPY (
          SELECT
            event_date, event_timestamp, event_name,
            list_filter([{params}], lambda x: x IS NOT NULL) AS event_params,
            user_id, user_pseudo_id,
            {{analytics_storage: 'Yes', ads_storage: 'Yes', uses_transient_token: 'No'}} AS privacy_info,
            {{category: device_category, operating_system: NULL::VARCHAR, web_info: {{browser: 'Chrome', hostname: 'shop.example.com'}}}} AS device,
            {{country: 'DE', region: NULL::VARCHAR, city: NULL::VARCHAR}} AS geo,
            {{name: NULL::VARCHAR, medium: NULL::VARCHAR, source: NULL::VARCHAR}} AS traffic_source,
            CASE WHEN coalesce(cts_manual_campaign_id, cts_manual_campaign_name, cts_manual_source, cts_manual_medium, cts_gclid) IS NULL THEN NULL
                 ELSE {{manual_campaign_id: cts_manual_campaign_id, manual_campaign_name: cts_manual_campaign_name,
                        manual_source: cts_manual_source, manual_medium: cts_manual_medium, manual_term: NULL::VARCHAR,
                        manual_content: NULL::VARCHAR, gclid: cts_gclid, dclid: NULL::VARCHAR, srsltid: NULL::VARCHAR}} END
              AS collected_traffic_source,
            CASE WHEN gads_campaign_id IS NULL THEN NULL
                 ELSE {{google_ads_campaign: {{customer_id: '{GOOGLE_ACCOUNT}', account_name: 'Shop', campaign_id: gads_campaign_id, campaign_name: gads_campaign_name}}}} END
              AS session_traffic_source_last_click,
            CASE WHEN event_name = 'purchase'
                 THEN {{purchase_revenue: value, purchase_revenue_in_usd: NULL::DOUBLE, transaction_id: transaction_id}} END AS ecommerce,
            'web' AS stream_id,
            'WEB' AS platform
          FROM flat
        ) TO '{out}' (FORMAT parquet, PARTITION_BY (event_date), WRITE_PARTITION_COLUMNS true,
                      OVERWRITE_OR_IGNORE true, FILENAME_PATTERN 'synth_{{uuid}}', COMPRESSION zstd)
        """  # noqa: S608 - generated from constants
    )
    con.close()


def _write_spend(
    lake: Lake, clicks: dict[tuple[str, str, date], int], start: date, end: date, rnd: random.Random
) -> None:
    rows: dict[tuple[Platform, str], list[SpendRow]] = defaultdict(list)
    day = start
    while day <= end:
        for platform, account, campaigns, currency, key in (
            (Platform.GOOGLE_ADS, GOOGLE_ACCOUNT, GOOGLE_CAMPAIGNS, "EUR", "google"),
            (Platform.META_ADS, META_ACCOUNT, META_CAMPAIGNS, "USD", "meta"),
        ):
            for cid, cname in campaigns:
                sessions = clicks.get((key, cid, day), 0)
                n_clicks = round(sessions / 0.9) + rnd.randint(0, 2)
                cost = round(n_clicks * CPC[key] * rnd.uniform(0.85, 1.15), 2)
                rows[(platform, account)].append(
                    SpendRow(
                        platform=platform,
                        account_id=account,
                        campaign_id=cid,
                        campaign_name=cname,
                        date=day,
                        currency=currency,
                        cost=Decimal(str(cost)),
                        impressions=int(n_clicks / CTR[key]),
                        clicks=n_clicks,
                        platform_conversions=0.0,
                        platform_conversion_value=0.0,
                    )
                )
        day += timedelta(days=1)
    for (platform, account), items in rows.items():
        lake.replace_spend(SpendWindow(platform=platform, account_id=account, start=start, end=end), items)


def reset(root: Path) -> None:
    import shutil

    for sub in ("events", "spend", "markov"):
        shutil.rmtree(root / sub, ignore_errors=True)
