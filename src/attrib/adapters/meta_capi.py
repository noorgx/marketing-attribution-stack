"""Meta Conversions API destination. Meta dedupes on event_name + event_id with the browser pixel."""

from __future__ import annotations

import contextlib
import time
from typing import Any

import httpx

from attrib.adapters.http_errors import call
from attrib.app.errors import PermanentError, RetryableError
from attrib.domain.events import EnrichedEvent

API_VERSION = "v27.0"
EVENT_MAP = {
    "page_view": "PageView",
    "view_item": "ViewContent",
    "add_to_cart": "AddToCart",
    "begin_checkout": "InitiateCheckout",
    "add_payment_info": "AddPaymentInfo",
    "purchase": "Purchase",
    "generate_lead": "Lead",
    "sign_up": "CompleteRegistration",
}
MAX_AGE_S = 7 * 24 * 3600  # older events make Meta reject the whole request
TRANSIENT_CODES = frozenset({1, 2, 4, 17, 32, 341, 613})


def capi_payload(e: EnrichedEvent) -> dict[str, Any]:
    user: dict[str, Any] = {}
    if e.user_data is not None:
        if e.user_data.em:
            user["em"] = [e.user_data.em]
        if e.user_data.ph:
            user["ph"] = [e.user_data.ph]
        if e.user_data.external_id:
            user["external_id"] = [e.user_data.external_id]
    for key, value in (
        ("client_ip_address", e.ip),
        ("client_user_agent", e.user_agent),
        ("fbc", e.fbc),
        ("fbp", e.fbp),
    ):
        if value:
            user[key] = value
    event: dict[str, Any] = {
        "event_name": EVENT_MAP[e.name],
        "event_time": e.event_ts_us // 1_000_000,
        "event_id": e.event_id,
        "action_source": "website",
        "user_data": user,
    }
    if e.page_location:
        event["event_source_url"] = e.page_location
    if e.ecommerce is not None:
        custom: dict[str, Any] = {"value": e.ecommerce.value, "currency": e.ecommerce.currency}
        if e.ecommerce.transaction_id:
            custom["order_id"] = e.ecommerce.transaction_id
        event["custom_data"] = custom
    return event


class MetaCapiDestination:
    name = "meta"

    def __init__(
        self,
        client: httpx.Client,
        pixel_id: str,
        access_token: str,
        test_event_code: str | None = None,
        base_url: str = "https://graph.facebook.com",
        now_s: Any = None,
    ) -> None:
        self._client = client
        self._pixel = pixel_id
        self._token = access_token
        self._test = test_event_code
        self._base = base_url.rstrip("/")
        self._now_s = now_s or (lambda: int(time.time()))

    def wants(self, event: EnrichedEvent) -> bool:
        return (
            event.consent.ads
            and event.name in EVENT_MAP
            and bool(event.user_agent)
            and self._now_s() - event.event_ts_us // 1_000_000 <= MAX_AGE_S
        )

    def send(self, event: EnrichedEvent) -> None:
        body: dict[str, Any] = {"data": [capi_payload(event)], "access_token": self._token}
        if self._test:
            body["test_event_code"] = self._test
        response = call(self._client, "meta", "POST", f"{self._base}/{API_VERSION}/{self._pixel}/events", json=body)
        if response.is_success:
            return
        error: dict[str, Any] = {}
        with contextlib.suppress(ValueError):
            error = response.json().get("error", {})
        code = error.get("code")
        message = f"meta: HTTP {response.status_code} code={code} {str(error.get('message', ''))[:200]}"
        if (
            response.status_code >= 500
            or response.status_code == 429
            or error.get("is_transient")
            or code in TRANSIENT_CODES
        ):
            raise RetryableError(message)
        raise PermanentError(message)
