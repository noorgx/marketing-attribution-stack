"""Turns a validated CollectEvent into the queue message. Pure functions."""

from __future__ import annotations

import hashlib
import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from attrib.domain.events import CollectEvent, EnrichedEvent, HashedUserData, TrafficSource

MAX_BACKDATE_US = 72 * 3600 * 1_000_000  # GA4 accepts events up to 72 hours old
MAX_FUTURE_US = 5 * 60 * 1_000_000
_NON_DIGITS = re.compile(r"\D")


@dataclass(frozen=True, slots=True)
class Stream:
    """A source of events with its own key. Server streams are trusted to pass client IP and UA."""

    stream_id: str
    server: bool = False


@dataclass(frozen=True, slots=True)
class RequestContext:
    ip: str | None
    user_agent: str | None
    received_ts_us: int


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email(email: str) -> str | None:
    e = email.strip().lower()
    return e if "@" in e and "." in e.rsplit("@", 1)[-1] else None


def normalize_phone(phone: str) -> str | None:
    """Meta rule: digits only, no leading zeros, country code included (send E.164)."""
    digits = _NON_DIGITS.sub("", phone).lstrip("0")
    return digits if 7 <= len(digits) <= 15 else None


def hash_user_data(event: CollectEvent) -> HashedUserData | None:
    em = ph = None
    if event.user_data is not None:
        if event.user_data.email and (n := normalize_email(event.user_data.email)):
            em = sha256(n)
        if event.user_data.phone and (p := normalize_phone(event.user_data.phone)):
            ph = sha256(p)
    external = sha256(event.user_id) if event.user_id else None
    if em is None and ph is None and external is None:
        return None
    return HashedUserData(em=em, ph=ph, external_id=external)


def truncate_ip(ip: str | None) -> str | None:
    """IPv4 keeps /24, IPv6 keeps /48. Invalid input gives None."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False).network_address)


def valid_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        return None


def parse_traffic(page_location: str | None) -> TrafficSource:
    if not page_location:
        return TrafficSource()
    query = parse_qs(urlsplit(page_location).query)

    def first(key: str) -> str | None:
        values = query.get(key)
        return values[0][:100] if values and values[0] else None

    return TrafficSource(
        campaign_id=first("utm_id"),
        campaign=first("utm_campaign"),
        source=first("utm_source"),
        medium=first("utm_medium"),
        term=first("utm_term"),
        content=first("utm_content"),
        gclid=first("gclid"),
        dclid=first("dclid"),
        fbclid=first("fbclid"),
    )


def device_from_ua(ua: str | None) -> tuple[str | None, str | None]:
    """Coarse device category and browser family. Kept even without ad consent; the full UA is not."""
    if not ua:
        return None, None
    if "iPad" in ua or "Tablet" in ua:
        category = "tablet"
    elif "Mobi" in ua or "iPhone" in ua or "Android" in ua:
        category = "mobile"
    else:
        category = "desktop"
    for token, family in (
        ("Edg/", "Edge"),
        ("OPR/", "Opera"),
        ("Firefox/", "Firefox"),
        ("Chrome/", "Chrome"),
        ("Safari/", "Safari"),
    ):
        if token in ua:
            return category, family
    return category, "(other)"


def event_time_us(timestamp_ms: int | None, received_ts_us: int) -> int:
    """Client time if plausible, otherwise receive time."""
    if timestamp_ms is None:
        return received_ts_us
    ts = timestamp_ms * 1000
    if received_ts_us - MAX_BACKDATE_US <= ts <= received_ts_us + MAX_FUTURE_US:
        return ts
    return received_ts_us


def enrich(event: CollectEvent, stream: Stream, ctx: RequestContext) -> EnrichedEvent:
    if stream.server:
        ip = valid_ip(event.client_ip) or valid_ip(ctx.ip)
        ua = event.client_user_agent or ctx.user_agent
    else:
        ip = valid_ip(ctx.ip)
        ua = ctx.user_agent
    ads = event.consent.ads
    category, browser = device_from_ua(ua)
    return EnrichedEvent(
        event_id=event.event_id,
        stream_id=stream.stream_id,
        name=event.name,
        client_id=event.client_id,
        user_id=event.user_id,
        session_id=event.session_id,
        event_ts_us=event_time_us(event.timestamp_ms, ctx.received_ts_us),
        received_ts_us=ctx.received_ts_us,
        page_location=event.page_location,
        page_referrer=event.page_referrer,
        page_title=event.page_title,
        params=event.params,
        consent=event.consent,
        traffic=parse_traffic(event.page_location),
        ecommerce=event.ecommerce,
        user_data=hash_user_data(event) if ads else None,
        fbc=event.fbc if ads else None,
        fbp=event.fbp if ads else None,
        ip_truncated=truncate_ip(ip),
        device_category=category,
        browser=browser,
        ip=ip if ads else None,
        user_agent=ua if ads else None,
    )
