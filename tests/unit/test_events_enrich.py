import hashlib

import pytest
from pydantic import ValidationError

from attrib.domain.enrich import (
    MAX_BACKDATE_US,
    RequestContext,
    Stream,
    device_from_ua,
    enrich,
    event_time_us,
    normalize_phone,
    parse_traffic,
    truncate_ip,
)
from attrib.domain.events import CollectEvent
from tests.factories import NOW_US, UA, raw_event


def test_valid_event_parses():
    e = CollectEvent.model_validate(raw_event())
    assert e.consent.analytics and e.consent.ads


@pytest.mark.parametrize(
    "over",
    [
        {"name": "1bad"},
        {"name": "x" * 41},
        {"event_id": "short"},
        {"params": {"ga_thing": 1}},
        {"params": {"_x": 1}},
        {"params": {f"p{i}": i for i in range(26)}},
        {"params": {"p": "x" * 101}},
        {"unknown_field": 1},
        {"ecommerce": {"value": 10, "currency": "eur"}},
    ],
)
def test_invalid_events_rejected(over):
    with pytest.raises(ValidationError):
        CollectEvent.model_validate(raw_event(**over))


def test_consent_defaults_to_denied():
    e = CollectEvent.model_validate({k: v for k, v in raw_event().items() if k != "consent"})
    assert not e.consent.analytics and not e.consent.ads


def test_email_and_phone_hashed_per_meta_rules():
    e = CollectEvent.model_validate(
        raw_event(user_data={"email": "  Jane.Doe@Example.COM ", "phone": "+49 (0)30 1234-567"})
    )
    out = enrich(e, Stream("web"), RequestContext("203.0.113.9", UA, NOW_US))
    assert out.user_data is not None
    assert out.user_data.em == hashlib.sha256(b"jane.doe@example.com").hexdigest()
    assert out.user_data.ph == hashlib.sha256(b"490301234567").hexdigest()
    assert "Jane" not in out.model_dump_json()


def test_no_ad_consent_drops_ip_ua_and_identifiers():
    consent = {"analytics_storage": "granted", "ad_storage": "denied"}
    e = CollectEvent.model_validate(raw_event(consent=consent, user_data={"email": "a@b.co"}, fbp="fb.1.1.1"))
    out = enrich(e, Stream("web"), RequestContext("203.0.113.9", UA, NOW_US))
    assert out.ip is None and out.user_agent is None and out.user_data is None and out.fbp is None
    assert out.ip_truncated == "203.0.113.0"
    assert out.device_category == "desktop" and out.browser == "Chrome"


def test_server_stream_may_pass_client_ip_browser_stream_may_not():
    e = CollectEvent.model_validate(raw_event(client_ip="198.51.100.4", client_user_agent="UA-from-sgtm"))
    ctx = RequestContext("10.0.0.1", "sGTM/1.0", NOW_US)
    server = enrich(e, Stream("sgtm", server=True), ctx)
    browser = enrich(e, Stream("web"), ctx)
    assert (server.ip, server.user_agent) == ("198.51.100.4", "UA-from-sgtm")
    assert (browser.ip, browser.user_agent) == ("10.0.0.1", "sGTM/1.0")


@pytest.mark.parametrize(
    ("ip", "expected"),
    [("203.0.113.77", "203.0.113.0"), ("2001:db8:abcd:12:1:2:3:4", "2001:db8:abcd::"), ("nope", None), (None, None)],
)
def test_truncate_ip(ip, expected):
    assert truncate_ip(ip) == expected


def test_phone_rules():
    assert normalize_phone("(650) 555-1212") == "6505551212"
    assert normalize_phone("12") is None


def test_event_time_clamped():
    assert event_time_us(NOW_US // 1000 - 1000, NOW_US) == NOW_US - 1_000_000
    assert event_time_us((NOW_US - MAX_BACKDATE_US - 1) // 1000, NOW_US) == NOW_US
    assert event_time_us(NOW_US // 1000 + 3_600_000, NOW_US) == NOW_US
    assert event_time_us(None, NOW_US) == NOW_US


def test_traffic_parsed_from_landing_url():
    t = parse_traffic("https://s.example/?gclid=G1&utm_id=99&utm_source=google&utm_medium=cpc&utm_campaign=brand")
    assert (t.gclid, t.campaign_id, t.source, t.medium, t.campaign) == ("G1", "99", "google", "cpc", "brand")
    assert parse_traffic(None).gclid is None


@pytest.mark.parametrize(
    ("ua", "expected"),
    [
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) AppleWebKit Safari/604.1", ("mobile", "Safari")),
        ("Mozilla/5.0 (iPad; CPU OS 18_0) Safari/604.1", ("tablet", "Safari")),
        ("Mozilla/5.0 (Windows NT 10.0) Firefox/140.0", ("desktop", "Firefox")),
        (None, (None, None)),
    ],
)
def test_device_from_ua(ua, expected):
    assert device_from_ua(ua) == expected
