from datetime import date

import httpx
import pytest
import respx

from attrib.adapters.ga4_mp import Ga4Destination, mp_payload
from attrib.adapters.google_ads import GoogleAdsSpend, OAuthToken, parse_rows
from attrib.adapters.meta_ads import MetaAdsSpend
from attrib.adapters.meta_capi import MetaCapiDestination, capi_payload
from attrib.app.errors import PermanentError, RetryableError
from attrib.domain.spend import Platform, SpendWindow
from tests.factories import NOW_US, enriched

pytestmark = pytest.mark.integration


@pytest.fixture
def http():
    with httpx.Client(timeout=2) as c:
        yield c


def test_ga4_payload_and_consent():
    e = enriched(name="purchase", ecommerce={"value": 10.0, "currency": "EUR", "transaction_id": "T1"}, user_id="u1")
    p = mp_payload(e)
    assert p["client_id"] == "123.456" and p["user_id"] == "u1"
    assert p["consent"] == {"ad_user_data": "GRANTED", "ad_personalization": "GRANTED"}
    params = p["events"][0]["params"]
    assert params["session_id"] == "1796000000" and params["transaction_id"] == "T1" and params["value"] == 10.0
    assert p["ip_override"] == "203.0.113.77"


@respx.mock
def test_ga4_send_and_errors(http):
    d = Ga4Destination(http, "G-TEST", "secret", now_us=lambda: NOW_US)
    route = respx.post("https://www.google-analytics.com/mp/collect").mock(return_value=httpx.Response(204))
    d.send(enriched())
    assert route.calls[0].request.url.params["measurement_id"] == "G-TEST"
    route.mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableError):
        d.send(enriched())
    route.mock(return_value=httpx.Response(400))
    with pytest.raises(PermanentError):
        d.send(enriched())
    route.mock(side_effect=httpx.ConnectTimeout("t"))
    with pytest.raises(RetryableError):
        d.send(enriched())


def test_ga4_wants():
    d = Ga4Destination(httpx.Client(), "G", "s", now_us=lambda: NOW_US)
    assert d.wants(enriched())
    assert not d.wants(enriched(name="session_start"))
    assert not d.wants(enriched(consent={"analytics_storage": "denied"}))
    assert not Ga4Destination(httpx.Client(), "G", "s", now_us=lambda: NOW_US + 73 * 3600 * 10**6).wants(enriched())


@respx.mock
def test_ga4_validation_server(http):
    d = Ga4Destination(http, "G-TEST", "secret")
    respx.post("https://www.google-analytics.com/debug/mp/collect").mock(
        return_value=httpx.Response(
            200, json={"validationMessages": [{"fieldPath": "events", "validationCode": "NAME_INVALID"}]}
        )
    )
    assert d.validate(enriched())[0]["validationCode"] == "NAME_INVALID"


def test_capi_payload():
    e = enriched(
        name="purchase",
        ecommerce={"value": 5.0, "currency": "USD", "transaction_id": "T9"},
        user_data={"email": "a@b.co"},
        fbc="fb.1.1.abc",
        fbp="fb.1.1.2",
    )
    ev = capi_payload(e)
    assert ev["event_name"] == "Purchase" and ev["event_id"] == "evt-00000001" and ev["action_source"] == "website"
    assert ev["event_time"] == NOW_US // 1_000_000
    assert len(ev["user_data"]["em"][0]) == 64 and ev["user_data"]["client_ip_address"] == "203.0.113.77"
    assert ev["custom_data"] == {"value": 5.0, "currency": "USD", "order_id": "T9"}


@respx.mock
def test_capi_send_errors(http):
    d = MetaCapiDestination(http, "PIXEL", "token", test_event_code="TEST1", now_s=lambda: NOW_US // 10**6)
    route = respx.post("https://graph.facebook.com/v27.0/PIXEL/events").mock(
        return_value=httpx.Response(200, json={"events_received": 1})
    )
    d.send(enriched())
    sent = route.calls[0].request
    assert b'"test_event_code":"TEST1"' in sent.content and b"token" in sent.content and "token" not in str(sent.url)
    route.mock(return_value=httpx.Response(400, json={"error": {"code": 613, "message": "rate"}}))
    with pytest.raises(RetryableError):
        d.send(enriched())
    route.mock(return_value=httpx.Response(400, json={"error": {"code": 100, "message": "bad param"}}))
    with pytest.raises(PermanentError):
        d.send(enriched())


def test_capi_wants():
    d = MetaCapiDestination(httpx.Client(), "P", "t", now_s=lambda: NOW_US // 10**6)
    assert d.wants(enriched())
    assert not d.wants(enriched(name="scroll"))
    assert not d.wants(
        enriched(consent={"analytics_storage": "granted", "ad_storage": "granted"})
    )  # ad_user_data denied
    old = MetaCapiDestination(httpx.Client(), "P", "t", now_s=lambda: NOW_US // 10**6 + 8 * 86400)
    assert not old.wants(enriched())


GADS_URL = "https://googleads.googleapis.com/v26/customers/1234567890/googleAds:searchStream"
GADS_ROW = {
    "customer": {"currencyCode": "EUR"},
    "campaign": {"resourceName": "customers/1/campaigns/42", "id": "42", "name": "Brand"},
    "metrics": {
        "costMicros": "12340000",
        "impressions": "1000",
        "clicks": "50",
        "conversions": 3.0,
        "conversionsValue": 210.5,
    },
    "segments": {"date": "2026-11-01"},
}


@respx.mock
def test_google_ads_fetch_retries_and_caches_token(http):
    token = respx.post("https://oauth2.googleapis.com/token").mock(
        return_value=httpx.Response(200, json={"access_token": "at", "expires_in": 3600})
    )
    search = respx.post(GADS_URL).mock(
        side_effect=[
            httpx.Response(429, json=[{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}]),
            httpx.Response(200, json=[{"results": [GADS_ROW], "fieldMask": "x"}]),
            httpx.Response(200, json=[{"results": [], "fieldMask": "x"}]),
        ]
    )
    src = GoogleAdsSpend(
        http, OAuthToken(http, "cid", "sec", "rt"), "devtoken", login_customer_id="111-222-3333", attempts=3, backoff=0
    )
    window = SpendWindow(
        platform=Platform.GOOGLE_ADS, account_id="123-456-7890", start=date(2026, 11, 1), end=date(2026, 11, 2)
    )
    rows = src.fetch(window)
    assert len(rows) == 1 and str(rows[0].cost) == "12.34" and rows[0].currency == "EUR" and rows[0].clicks == 50
    req = search.calls[1].request
    assert req.headers["developer-token"] == "devtoken" and req.headers["login-customer-id"] == "1112223333"
    assert b"BETWEEN '2026-11-01' AND '2026-11-02'" in req.content
    src.fetch(window)
    assert token.call_count == 1


@respx.mock
def test_google_ads_permanent_error(http):
    respx.post("https://oauth2.googleapis.com/token").mock(return_value=httpx.Response(200, json={"access_token": "a"}))
    respx.post(GADS_URL).mock(
        return_value=httpx.Response(400, json=[{"error": {"code": 400, "status": "INVALID_ARGUMENT"}}])
    )
    src = GoogleAdsSpend(http, OAuthToken(http, "c", "s", "r"), "d", attempts=2, backoff=0)
    with pytest.raises(PermanentError):
        src.fetch(
            SpendWindow(
                platform=Platform.GOOGLE_ADS, account_id="1234567890", start=date(2026, 11, 1), end=date(2026, 11, 1)
            )
        )


def test_parse_rows_empty():
    assert parse_rows([{"fieldMask": "x"}], "1") == []


META_URL = "https://graph.facebook.com/v27.0/act_42/insights"


def meta_row(day, cid="9"):
    return {
        "campaign_id": cid,
        "campaign_name": "Prospecting",
        "spend": "10.50",
        "impressions": "900",
        "clicks": "30",
        "account_currency": "USD",
        "date_start": day,
        "actions": [{"action_type": "purchase", "value": "2"}, {"action_type": "link_click", "value": "30"}],
        "action_values": [{"action_type": "purchase", "value": "99.9"}],
    }


@respx.mock
def test_meta_paging_throttle_and_split(http):
    sleeps = []
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        tr = request.url.params.get("time_range", "")
        if calls["n"] == 1:  # first, too much data for the full range
            return httpx.Response(400, json={"error": {"code": 100, "error_subcode": 1487534}})
        if "after" in str(request.url):
            return httpx.Response(200, json={"data": [meta_row("2026-11-02", "10")]})
        if '"since": "2026-11-01"' in tr:
            return httpx.Response(
                200,
                json={"data": [meta_row("2026-11-01")], "paging": {"next": META_URL + "?after=abc"}},
                headers={"x-fb-ads-insights-throttle": '{"app_id_util_pct": 80, "acc_id_util_pct": 10}'},
            )
        return httpx.Response(200, json={"data": [meta_row("2026-11-03")]})

    respx.get(url__startswith=META_URL).mock(side_effect=handler)
    src = MetaAdsSpend(http, "tok", sleep=sleeps.append)
    rows = src.fetch(
        SpendWindow(platform=Platform.META_ADS, account_id="act_42", start=date(2026, 11, 1), end=date(2026, 11, 3))
    )
    assert sorted(r.date.isoformat() for r in rows) == ["2026-11-01", "2026-11-02", "2026-11-03"]
    assert (
        rows[0].platform_conversions == 2 and rows[0].platform_conversion_value == 99.9 and str(rows[0].cost) == "10.50"
    )
    assert sleeps == [30]


@respx.mock
def test_meta_throttle_code_retries(http):
    respx.get(url__startswith=META_URL).mock(
        side_effect=[
            httpx.Response(400, json={"error": {"code": 17, "message": "limit"}}),
            httpx.Response(200, json={"data": []}),
        ]
    )
    src = MetaAdsSpend(http, "tok", attempts=2, backoff=0)
    assert (
        src.fetch(
            SpendWindow(platform=Platform.META_ADS, account_id="42", start=date(2026, 11, 1), end=date(2026, 11, 1))
        )
        == []
    )
