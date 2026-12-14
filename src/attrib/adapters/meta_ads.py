"""Meta Marketing API spend source (Insights, campaign level, one row per day)."""

from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential, wait_random

from attrib.adapters.http_errors import call
from attrib.app.errors import PermanentError, RetryableError
from attrib.domain.spend import Platform, SpendRow, SpendWindow

API_VERSION = "v27.0"
FIELDS = "campaign_id,campaign_name,spend,impressions,clicks,actions,action_values,account_currency,date_start"
THROTTLE_CODES = frozenset({4, 17, 32, 613, *range(80000, 80015)})
TOO_MUCH_DATA = 1487534  # error 100 subcode: narrow the query
SLOW_DOWN_PCT = 75.0


class TooMuchData(Exception):
    pass


def _action(values: list[dict[str, Any]] | None, action_type: str) -> float:
    return sum(float(v.get("value", 0)) for v in values or [] if v.get("action_type") == action_type)


def parse_insights(rows: list[dict[str, Any]], account_id: str, action_type: str) -> list[SpendRow]:
    return [
        SpendRow(
            platform=Platform.META_ADS,
            account_id=account_id,
            campaign_id=str(r["campaign_id"]),
            campaign_name=r.get("campaign_name", ""),
            date=r["date_start"],
            currency=r.get("account_currency", "USD"),
            cost=Decimal(str(r.get("spend", "0"))),
            impressions=int(r.get("impressions", 0)),
            clicks=int(r.get("clicks", 0)),
            platform_conversions=_action(r.get("actions"), action_type),
            platform_conversion_value=_action(r.get("action_values"), action_type),
        )
        for r in rows
    ]


def throttle_pct(headers: httpx.Headers) -> float:
    raw = headers.get("x-fb-ads-insights-throttle")
    if not raw:
        return 0.0
    try:
        data = json.loads(raw)
        return max(float(data.get("app_id_util_pct", 0)), float(data.get("acc_id_util_pct", 0)))
    except (ValueError, TypeError):
        return 0.0


class MetaAdsSpend:
    platform_name = Platform.META_ADS.value

    def __init__(
        self,
        client: httpx.Client,
        access_token: str,
        conversion_action: str = "purchase",
        base_url: str = "https://graph.facebook.com",
        attempts: int = 5,
        backoff: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._token = access_token
        self._action = conversion_action
        self._base = base_url.rstrip("/")
        self._attempts = attempts
        self._backoff = backoff
        self._sleep = sleep

    def _get(self, url: str, params: dict[str, str] | None) -> dict[str, Any]:
        @retry(
            retry=retry_if_exception_type(RetryableError),
            stop=stop_after_attempt(self._attempts),
            wait=wait_exponential(multiplier=self._backoff, max=120) + wait_random(0, self._backoff),
            reraise=True,
        )
        def run() -> dict[str, Any]:
            response = call(
                self._client, "meta-ads", "GET", url, params=params, headers={"Authorization": f"Bearer {self._token}"}
            )
            if response.is_success:
                if throttle_pct(response.headers) >= SLOW_DOWN_PCT:
                    self._sleep(30)
                body: dict[str, Any] = response.json()
                return body
            error: dict[str, Any] = {}
            with contextlib.suppress(ValueError):
                error = response.json().get("error", {})
            code, sub = error.get("code"), error.get("error_subcode")
            msg = f"meta-ads: HTTP {response.status_code} code={code} sub={sub}"
            if code == 100 and sub == TOO_MUCH_DATA:
                raise TooMuchData(msg)
            if (
                response.status_code >= 500
                or response.status_code == 429
                or code in THROTTLE_CODES
                or error.get("is_transient")
            ):
                raise RetryableError(msg)
            raise PermanentError(msg)

        return run()

    def _fetch_range(self, account: str, start: date, end: date) -> list[dict[str, Any]]:
        params: dict[str, str] | None = {
            "level": "campaign",
            "fields": FIELDS,
            "time_range": json.dumps({"since": start.isoformat(), "until": end.isoformat()}),
            "time_increment": "1",
            "limit": "500",
        }
        url: str | None = f"{self._base}/{API_VERSION}/act_{account}/insights"
        rows: list[dict[str, Any]] = []
        try:
            while url:
                page = self._get(url, params)
                rows.extend(page.get("data", []))
                url = page.get("paging", {}).get("next")
                params = None  # the next URL carries the query
        except TooMuchData:
            if start == end:
                raise PermanentError(f"meta-ads: one day of account {account} is over the data limit") from None
            mid = start + timedelta(days=(end - start).days // 2)
            return self._fetch_range(account, start, mid) + self._fetch_range(account, mid + timedelta(days=1), end)
        return rows

    def fetch(self, window: SpendWindow) -> list[SpendRow]:
        account = window.account_id.removeprefix("act_")
        return parse_insights(self._fetch_range(account, window.start, window.end), window.account_id, self._action)
