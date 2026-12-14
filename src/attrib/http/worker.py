"""Pub/Sub push endpoint. One push subscription per destination.

2xx acks. 503 makes Pub/Sub redeliver with the subscription's backoff; after max delivery attempts
the message moves to the DLQ topic. Cloud Run IAM checks the push OIDC token before this code runs.
"""

from __future__ import annotations

import base64
import binascii

from fastapi import FastAPI, Response
from pydantic import BaseModel

from attrib.app.deliver import Handler, Outcome
from attrib.http.common import install, problem
from attrib.observability import DELIVERIES


class PushMessage(BaseModel):
    data: str
    messageId: str
    attributes: dict[str, str] | None = None


class PushEnvelope(BaseModel):
    message: PushMessage
    subscription: str


def create_app(handlers: dict[str, Handler]) -> FastAPI:
    app = FastAPI(title="attrib worker", version="1.0.0")
    install(app)

    @app.post("/push/{destination}", status_code=204, responses={404: {}, 503: {"description": "Retry later"}})
    def push(destination: str, envelope: PushEnvelope) -> Response:
        handler = handlers.get(destination)
        if handler is None:
            return problem(404, "Unknown destination")
        try:
            body = base64.b64decode(envelope.message.data, validate=True)
        except (binascii.Error, ValueError):
            body = b""
        result = handler(body)
        DELIVERIES.labels(destination, result.outcome.value).inc()
        if result.outcome is Outcome.RETRY:
            return problem(503, "Retry", result.error)
        return Response(status_code=204)

    return app
