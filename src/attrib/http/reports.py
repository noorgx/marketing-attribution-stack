"""Reports API over the marts. API key auth, ETag and Cache-Control."""

from __future__ import annotations

import hmac
from datetime import date
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel

from attrib.app.errors import RetryableError
from attrib.app.reports import ReportService
from attrib.http.common import install
from attrib.observability import REPORT_CACHE


class ReportOut(BaseModel):
    report: str
    model: str
    start: date
    end: date
    rows: list[dict[str, Any]]


def create_app(service: ReportService, api_keys: list[str]) -> FastAPI:
    app = FastAPI(title="attrib reports", version="1.0.0")
    install(app)
    keys = [k.encode() for k in api_keys]

    def auth(x_api_key: Annotated[str | None, Header()] = None) -> None:
        given = (x_api_key or "").encode()
        if not any(hmac.compare_digest(given, k) for k in keys):
            raise HTTPException(401, "Invalid API key")

    @app.get(
        "/v1/reports/{name}",
        response_model=ReportOut,
        dependencies=[Depends(auth)],
        responses={
            304: {"description": "Not modified"},
            401: {},
            404: {},
            422: {},
            503: {"description": "Build running, retry"},
        },
    )
    def report(
        name: str,
        request: Request,
        response: Response,
        start: Annotated[date, Query()],
        end: Annotated[date, Query()],
        model: Annotated[str, Query()] = "linear",
    ) -> Any:
        if end < start or (end - start).days > 400:
            raise HTTPException(422, "end must be on or after start, at most 400 days")
        hits = service.hits
        try:
            etag, rows = service.get(name, start, end, model)
        except KeyError:
            raise HTTPException(404, "Unknown report") from None
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except RetryableError as exc:
            raise HTTPException(503, str(exc), headers={"Retry-After": "30"}) from None
        REPORT_CACHE.labels("hit" if service.hits > hits else "miss").inc()
        tag = f'"{etag}"'
        headers = {"ETag": tag, "Cache-Control": "private, max-age=60"}
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers=headers)
        response.headers.update(headers)
        return {"report": name, "model": model, "start": start, "end": end, "rows": rows}

    return app
