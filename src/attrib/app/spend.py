"""Ad spend ingestion. Each run reloads a trailing window, because platforms revise recent days."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import structlog

from attrib.domain.spend import Platform, SpendWindow
from attrib.ports import SpendSource, SpendStore

log = structlog.get_logger()

LOOKBACK_DAYS = {Platform.GOOGLE_ADS: 14, Platform.META_ADS: 28}
MAX_CHUNK_DAYS = 31


@dataclass(frozen=True, slots=True)
class Account:
    platform: Platform
    account_id: str


@dataclass(frozen=True, slots=True)
class LoadReport:
    platform: str
    account_id: str
    start: date
    end: date
    rows: int
    error: str | None = None


def windows(account: Account, start: date, end: date) -> list[SpendWindow]:
    out: list[SpendWindow] = []
    cur = start
    while cur <= end:
        stop = min(end, cur + timedelta(days=MAX_CHUNK_DAYS - 1))
        out.append(SpendWindow(platform=account.platform, account_id=account.account_id, start=cur, end=stop))
        cur = stop + timedelta(days=1)
    return out


def default_range(platform: Platform, today: date) -> tuple[date, date]:
    end = today - timedelta(days=1)
    return end - timedelta(days=LOOKBACK_DAYS[platform] - 1), end


def ingest_spend(
    sources: dict[Platform, SpendSource],
    store: SpendStore,
    accounts: Sequence[Account],
    today: date,
    start: date | None = None,
    end: date | None = None,
) -> list[LoadReport]:
    """Loads every account. One failing account does not stop the others; its error is reported."""
    reports: list[LoadReport] = []
    for account in accounts:
        source = sources.get(account.platform)
        s, e = (start, end) if start and end else default_range(account.platform, today)
        for window in windows(account, s, e):
            if source is None:
                reports.append(
                    LoadReport(
                        account.platform.value, account.account_id, window.start, window.end, 0, "no source configured"
                    )
                )
                continue
            try:
                rows = source.fetch(window)
                written = store.replace_spend(window, rows)
                reports.append(
                    LoadReport(account.platform.value, account.account_id, window.start, window.end, written)
                )
                log.info("spend_loaded", platform=account.platform.value, account=account.account_id, rows=written)
            except Exception as exc:
                log.error("spend_failed", platform=account.platform.value, account=account.account_id, error=str(exc))
                reports.append(
                    LoadReport(account.platform.value, account.account_id, window.start, window.end, 0, str(exc))
                )
    return reports
