"""Google Ads API spend source over REST (googleAds:searchStream)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential, wait_random

from attrib.adapters.http_errors import call, raise_for
from attrib.app.errors import RetryableError
from attrib.domain.spend import Platform, SpendRow, SpendWindow

API_VERSION = "v26"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - URL, not a secret
RETRY_STATUSES = ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED")

GAQL = """
SELECT customer.currency_code, campaign.id, campaign.name, segments.date,
       metrics.cost_micros, metrics.impressions, metrics.clicks,
       metrics.conversions, metrics.conversions_value
FROM campaign
WHERE segments.date BETWEEN '{start}' AND '{end}'
  AND metrics.impressions > 0
""".strip()


class OAuthToken:
    """Access token from a refresh token, cached until 60 s before expiry."""

    def __init__(
        self,
        client: httpx.Client,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._form = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
        }
        self._clock = clock
        self._token: str | None = None
        self._expires = 0.0
        self._lock = threading.Lock()

    def get(self) -> str:
        with self._lock:
            if self._token is None or self._clock() >= self._expires:
                response = call(self._client, "google-oauth", "POST", TOKEN_URL, data=self._form)
                raise_for(response, "google-oauth")
                body = response.json()
                self._token = str(body["access_token"])
                self._expires = self._clock() + float(body.get("expires_in", 3600)) - 60
            return self._token


def parse_rows(chunks: list[dict[str, Any]], account_id: str) -> list[SpendRow]:
    rows: list[SpendRow] = []
    for chunk in chunks:
        for r in chunk.get("results", []):
            m = r.get("metrics", {})
            rows.append(
                SpendRow(
                    platform=Platform.GOOGLE_ADS,
                    account_id=account_id,
                    campaign_id=str(r["campaign"]["id"]),
                    campaign_name=r["campaign"].get("name", ""),
                    date=r["segments"]["date"],
                    currency=r.get("customer", {}).get("currencyCode", "USD"),
                    cost=Decimal(str(m.get("costMicros", "0"))) / Decimal(1_000_000),
                    impressions=int(m.get("impressions", 0)),
                    clicks=int(m.get("clicks", 0)),
                    platform_conversions=float(m.get("conversions", 0.0)),
                    platform_conversion_value=float(m.get("conversionsValue", 0.0)),
                )
            )
    return rows


class GoogleAdsSpend:
    platform_name = Platform.GOOGLE_ADS.value

    def __init__(
        self,
        client: httpx.Client,
        token: OAuthToken,
        developer_token: str,
        login_customer_id: str | None = None,
        base_url: str = "https://googleads.googleapis.com",
        attempts: int = 5,
        backoff: float = 1.0,
    ) -> None:
        self._client = client
        self._token = token
        self._dev = developer_token
        self._login = login_customer_id
        self._base = base_url.rstrip("/")
        self._attempts = attempts
        self._backoff = backoff

    def fetch(self, window: SpendWindow) -> list[SpendRow]:
        customer = window.account_id.replace("-", "")

        @retry(
            retry=retry_if_exception_type(RetryableError),
            stop=stop_after_attempt(self._attempts),
            wait=wait_exponential(multiplier=self._backoff, max=60) + wait_random(0, self._backoff),
            reraise=True,
        )
        def run() -> list[dict[str, Any]]:
            headers = {"Authorization": f"Bearer {self._token.get()}", "developer-token": self._dev}
            if self._login:
                headers["login-customer-id"] = self._login.replace("-", "")
            response = call(
                self._client,
                "google-ads",
                "POST",
                f"{self._base}/{API_VERSION}/customers/{customer}/googleAds:searchStream",
                headers=headers,
                json={"query": GAQL.format(start=window.start.isoformat(), end=window.end.isoformat())},
            )
            transient = False
            if not response.is_success:
                try:
                    payload = response.json()
                    err = (payload[0] if isinstance(payload, list) else payload).get("error", {})
                    transient = err.get("status") in RETRY_STATUSES
                except (ValueError, AttributeError, IndexError):
                    pass
            raise_for(response, "google-ads", transient=transient)
            body = response.json()
            return body if isinstance(body, list) else [body]

        return parse_rows(run(), customer)
