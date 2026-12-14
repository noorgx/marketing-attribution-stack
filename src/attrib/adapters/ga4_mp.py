"""GA4 Measurement Protocol destination.

POST /mp/collect returns 2xx even for bad payloads, so the payload is checked against the documented
limits here, and the validation server (/debug/mp/collect) is used in the integration check.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from attrib.adapters.http_errors import call, raise_for
from attrib.domain.events import EnrichedEvent

RESERVED_EVENTS = frozenset(
    {
        "session_start",
        "first_visit",
        "user_engagement",
        "first_open",
        "error",
        "ad_impression",
        "screen_view",
        "in_app_purchase",
    }
)
MAX_AGE_US = 72 * 3600 * 1_000_000


def _consent(granted: bool) -> str:
    return "GRANTED" if granted else "DENIED"


def mp_payload(e: EnrichedEvent) -> dict[str, Any]:
    params: dict[str, Any] = {k: v for k, v in e.params.items()}
    if e.session_id is not None:
        params["session_id"] = str(e.session_id)
    params.setdefault("engagement_time_msec", 1)
    for key, value in (
        ("page_location", e.page_location),
        ("page_referrer", e.page_referrer),
        ("page_title", e.page_title),
    ):
        if value:
            params[key] = value[:100] if key == "page_title" else value
    if e.ecommerce is not None:
        params["value"] = e.ecommerce.value
        params["currency"] = e.ecommerce.currency
        if e.ecommerce.transaction_id:
            params["transaction_id"] = e.ecommerce.transaction_id
    body: dict[str, Any] = {
        "client_id": e.client_id,
        "timestamp_micros": e.event_ts_us,
        "consent": {
            "ad_user_data": _consent(e.consent.ad_user_data == "granted"),
            "ad_personalization": _consent(e.consent.ad_personalization == "granted"),
        },
        "events": [{"name": e.name, "params": params}],
    }
    if e.user_id:
        body["user_id"] = e.user_id
    if e.ip:
        body["ip_override"] = e.ip
    return body


class Ga4Destination:
    name = "ga4"

    def __init__(
        self,
        client: httpx.Client,
        measurement_id: str,
        api_secret: str,
        base_url: str = "https://www.google-analytics.com",
        now_us: Any = None,
    ) -> None:
        self._client = client
        self._measurement_id = measurement_id
        self._api_secret = api_secret
        self._base = base_url.rstrip("/")
        self._now_us = now_us or (lambda: int(time.time() * 1_000_000))

    def wants(self, event: EnrichedEvent) -> bool:
        return (
            event.consent.analytics
            and event.name not in RESERVED_EVENTS
            and self._now_us() - event.event_ts_us <= MAX_AGE_US
        )

    def send(self, event: EnrichedEvent) -> None:
        response = call(
            self._client,
            "ga4",
            "POST",
            f"{self._base}/mp/collect",
            params={"measurement_id": self._measurement_id, "api_secret": self._api_secret},
            json=mp_payload(event),
        )
        raise_for(response, "ga4")

    def validate(self, event: EnrichedEvent) -> list[dict[str, Any]]:
        """Runs the payload through the GA4 validation server. Empty list means valid."""
        response = call(
            self._client,
            "ga4-debug",
            "POST",
            f"{self._base}/debug/mp/collect",
            params={"measurement_id": self._measurement_id, "api_secret": self._api_secret},
            json={**mp_payload(event), "validation_behavior": "ENFORCE_RECOMMENDATIONS"},
        )
        raise_for(response, "ga4-debug")
        messages: list[dict[str, Any]] = response.json().get("validationMessages", [])
        return messages
