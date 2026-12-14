"""Maps HTTP outcomes of outside APIs to retryable or permanent errors."""

from __future__ import annotations

import httpx

from attrib.app.errors import PermanentError, RetryableError


def raise_for(response: httpx.Response, what: str, transient: bool = False) -> None:
    if response.is_success:
        return
    detail = response.text[:300]
    if transient or response.status_code == 429 or response.status_code >= 500:
        raise RetryableError(f"{what}: HTTP {response.status_code} {detail}")
    raise PermanentError(f"{what}: HTTP {response.status_code} {detail}")


def call(client: httpx.Client, what: str, method: str, url: str, **kwargs: object) -> httpx.Response:
    try:
        return client.request(method, url, **kwargs)  # type: ignore[arg-type]
    except httpx.TimeoutException as exc:
        raise RetryableError(f"{what}: timeout") from exc
    except httpx.TransportError as exc:
        raise RetryableError(f"{what}: {type(exc).__name__}") from exc
