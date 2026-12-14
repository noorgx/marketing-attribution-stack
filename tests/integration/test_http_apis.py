import base64
import json
from datetime import date

import jsonschema
import pytest
from fastapi.testclient import TestClient

from attrib.app.collect import Collector
from attrib.app.deliver import Outcome, Result
from attrib.app.reports import ReportService
from attrib.domain.enrich import Stream
from attrib.http import collector, reports, worker
from tests.factories import MemoryQueue, raw_event

pytestmark = pytest.mark.integration
ORIGIN = "https://shop.example.com"


@pytest.fixture
def queue():
    return MemoryQueue()


@pytest.fixture
def client(queue):
    app = collector.create_app(
        Collector(queue),
        {"pk_web": Stream("web"), "sk_sgtm": Stream("sgtm", server=True)},
        [ORIGIN],
        rate_per_second=1000,
        burst=1000,
        max_body_bytes=8000,
    )
    return TestClient(app)


def schema_for(app, path, method, status):
    spec = app.openapi()
    ref = spec["paths"][path][method]["responses"][str(status)]["content"]["application/json"]["schema"]
    return {**ref, "components": spec["components"]} if "$ref" in ref else ref


def test_accepts_events_and_matches_openapi(client, queue):
    r = client.post(
        "/v1/events", headers={"x-stream-key": "pk_web", "user-agent": "UA/1"}, json={"events": [raw_event()]}
    )
    assert r.status_code == 202
    body = r.json()
    assert body == {"accepted": 1, "duplicates": 0, "rejected": []}
    spec = client.app.openapi()
    jsonschema.validate(body, {"$ref": "#/components/schemas/CollectResponse", "components": spec["components"]})
    assert queue.events[0].stream_id == "web"


def test_sendbeacon_text_plain_with_key_in_query(client, queue):
    r = client.post(
        "/v1/events?k=pk_web", content=json.dumps({"events": [raw_event()]}), headers={"content-type": "text/plain"}
    )
    assert r.status_code == 202 and len(queue.events) == 1


def test_problem_details(client):
    r = client.post("/v1/events", json={"events": [raw_event()]})
    assert r.status_code == 401 and r.headers["content-type"] == "application/problem+json"
    assert r.json()["title"] == "Unknown stream key"
    assert client.post("/v1/events?k=pk_web", content=b"not json").status_code == 400
    bad = client.post("/v1/events?k=pk_web", json={"events": [raw_event(name="1x")]})
    assert bad.status_code == 422 and bad.json()["rejected"][0]["index"] == 0
    big = client.post("/v1/events?k=pk_web", content=b"x" * 9000)
    assert big.status_code == 413
    many = client.post("/v1/events?k=pk_web", json={"events": [raw_event(event_id=f"evt-{i:08d}") for i in range(26)]})
    assert many.status_code in (413,)


def test_queue_outage_is_503_with_retry_after(client, queue):
    queue.fail = True
    r = client.post("/v1/events?k=pk_web", json={"events": [raw_event()]})
    assert r.status_code == 503 and r.headers["retry-after"] == "5"


def test_rate_limit(queue):
    app = collector.create_app(Collector(queue), {"k": Stream("web")}, [], rate_per_second=0.001, burst=2)
    c = TestClient(app)
    codes = [
        c.post("/v1/events?k=k", json={"events": [raw_event(event_id=f"evt-{i:08d}")]}).status_code for i in range(3)
    ]
    assert codes == [202, 202, 429]


def test_client_ip_from_forwarded_header(client, queue):
    client.post(
        "/v1/events?k=pk_web", json={"events": [raw_event()]}, headers={"x-forwarded-for": "1.1.1.1, 198.51.100.7"}
    )
    assert queue.events[0].ip == "198.51.100.7"


def test_cors_preflight(client):
    r = client.options(
        "/v1/events",
        headers={
            "origin": ORIGIN,
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type,x-stream-key",
        },
    )
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == ORIGIN
    denied = client.options(
        "/v1/events", headers={"origin": "https://evil.example", "access-control-request-method": "POST"}
    )
    assert "access-control-allow-origin" not in denied.headers


def test_worker_push_outcomes():
    outcomes = {
        "warehouse": Result(Outcome.DONE),
        "ga4": Result(Outcome.RETRY, "503"),
        "meta": Result(Outcome.DEAD, "400"),
    }
    seen = []

    def make(name):
        def h(body):
            seen.append(body)
            return outcomes[name]

        return h

    c = TestClient(worker.create_app({n: make(n) for n in outcomes}))
    env = {
        "message": {"data": base64.b64encode(b"{}").decode(), "messageId": "1"},
        "subscription": "projects/p/subscriptions/s",
    }
    assert c.post("/push/warehouse", json=env).status_code == 204
    assert c.post("/push/ga4", json=env).status_code == 503
    assert c.post("/push/meta", json=env).status_code == 204
    assert c.post("/push/nope", json=env).status_code == 404
    assert seen[0] == b"{}"


class Reader:
    def data_version(self):
        return "v1"

    def query(self, name, params):
        return [{"channel": "Email", "spend": 0.0}]


def test_reports_auth_etag_304():
    key = "k" * 32
    c = TestClient(reports.create_app(ReportService(Reader()), [key]))
    url = "/v1/reports/channels?start=2026-11-01&end=2026-11-30&model=markov"
    assert c.get(url).status_code == 401
    r = c.get(url, headers={"x-api-key": key})
    assert r.status_code == 200 and r.json()["rows"][0]["channel"] == "Email"
    etag = r.headers["etag"]
    assert c.get(url, headers={"x-api-key": key, "if-none-match": etag}).status_code == 304
    assert c.get("/v1/reports/nope?start=2026-11-01&end=2026-11-30", headers={"x-api-key": key}).status_code == 404
    assert c.get("/v1/reports/channels?start=2026-11-30&end=2026-11-01", headers={"x-api-key": key}).status_code == 422
    assert date.fromisoformat(r.json()["start"]) == date(2026, 11, 1)


def test_contract_files_are_current():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    from scripts import export_contracts  # noqa: F401  (import check)

    saved = json.loads((root / "contracts/openapi-collector.json").read_text())
    app = collector.create_app(Collector(MemoryQueue()), {}, [])
    assert saved == json.loads(json.dumps(app.openapi()))
