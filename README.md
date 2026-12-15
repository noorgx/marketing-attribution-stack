# Marketing Attribution Stack

Server-side tracking, ad spend from Google Ads and Meta, multi-touch attribution in SQL, ROAS and CAC for Looker Studio and Tableau.

Showcase project: all numbers below come from synthetic data and local runs, not from a client.

![Containers](docs/diagrams/02-containers.png)

## What it does
- **Collect:** first-party collector (`POST /v1/events`) for the browser tag (`web/attrib.js`, sendBeacon) and for server-side GTM (`sgtm/attrib-forwarder.tpl`).
  - Validates each event, hashes email and phone (SHA-256, Meta rules), truncates IPs, applies Consent Mode v2.
  - Publishes to Pub/Sub. One subscription each for BigQuery, GA4 Measurement Protocol and Meta Conversions API.
- **Spend:** Google Ads API v26 (GAQL, searchStream) and Meta Marketing API v27 (Insights), daily, reloading a trailing window.
- **Model (dbt, BigQuery or DuckDB):** GA4 export shape in, sessions with GA4-style channel rules, identity stitching, 30-day lookback.
- **Attribute:** 7 models: first touch, last touch, last non-direct, linear, time decay, position based, Markov chain (removal effect).
- **Report:** `fct_channel_daily` and `fct_cac_monthly` for Looker Studio (marketing) and Tableau (leadership), plus a cached JSON reports API.

## Run it
```bash
docker compose up --build                                # collector :8080, reports API :8082, worker, Prometheus
docker compose run --rm pipeline attrib synth --users 20000
docker compose run --rm pipeline                         # dbt + Markov
curl -H "x-api-key: local-report-key-change-me-0000" \
  "localhost:8082/v1/reports/channels?start=2026-09-01&end=2026-11-30&model=markov"
```
Without Docker: `uv sync --all-extras && uv run attrib synth && uv run attrib pipeline --skip-spend`.
Production: `deploy/terraform` (Cloud Run, Pub/Sub, BigQuery, Firestore, Secret Manager, Scheduler, Monitoring). Steps: [docs/runbook.md](docs/runbook.md).

## Numbers (showcase, local machine, 20 CPUs)
| Check | Result |
|---|---|
| Tests | 102 pass, plus 2 against the Pub/Sub and Firestore emulators |
| dbt | 35 data tests and 2 unit tests (hand-calculated credits, channel rules) |
| SQL vs Python reference | every credit of every model matches to 1e-7 |
| Pipeline, 500,000 users, 4.1 M events | 27.8 s (dbt 19.4 s + 8.3 s, Markov 0.2 s) |
| Collector, k6 300 req/s x 60 s, 5 events each | 0 errors, p50 2.4 ms, p95 19 ms, p99 46 ms |
| Local worker drain | 3,665 events/s into the lake |

Details: [bench/results.json](bench/results.json), [loadtest/results.md](loadtest/results.md).

Model choice moves credit (20,000 users, 90 days): Paid Social gets 28% of conversions on first touch and 13% on last touch.

## Screenshots
Local run on the synthetic warehouse (20,000 users, 90 days).

| | |
|---|---|
| ![Model comparison](docs/screenshots/04-model-comparison.png) **Credit by model:** Paid Social 28.1% on first touch vs 13.1% on last touch; Markov gives Paid Search 31.4% | ![Report API](docs/screenshots/03-report-api.png) **Reports API:** channels report on the Markov model, key in a header, ETag + cache headers |
| ![dbt DAG](docs/screenshots/01-dbt-dag.png) **dbt lineage:** GA4 events and ad spend to sessions, identity, touchpoints, 7 models, Markov, conservation tests | ![dbt model](docs/screenshots/02-dbt-model.png) **fct_attribution** in dbt docs |

Looker Studio and Tableau dashboards need the owner's accounts: setup in `dashboards/`.

## Design
- Hexagonal modules: `domain/` (pure), `ports.py`, `app/` (use cases), `adapters/`, `http/`.
- Contracts: OpenAPI per service and an AsyncAPI file for the queue, generated from code (`contracts/`). CI fails if they drift.
- Reliability: Pub/Sub retries 10 s to 600 s, DLQ after 5 attempts, permanent errors go straight to the DLQ.
  - Delivery log in Firestore so GA4 gets each event once.
  - BigQuery insertId plus dedupe in staging.
  - Same semantics in a SQLite queue for local runs.
- Security: one service account per role, secrets in Secret Manager, API keys compared in constant time, Trivy and pip-audit in CI.
- Observability: JSON logs with request id, Prometheus metrics, OpenTelemetry traces (OTLP), alerts on DLQ, backlog and the 5xx SLO.
- Decisions: [docs/adr](docs/adr) (7 ADRs). Diagrams: [docs/diagrams](docs/diagrams) (9 pages, draw.io).

## Cost (estimate, small site)
About 100 to 150 USD a month on GCP. Most of it is the two always-on sGTM servers: 1 vCPU each with CPU always allocated, roughly 50 USD each at Cloud Run list prices. Without sGTM: Cloud Run, Pub/Sub, Firestore and BigQuery stay near free-tier levels below about 1 M events a month.

## Layout
```
src/attrib/   collector, worker, reports API, pipeline, adapters
dbt/          staging, intermediate, marts, tests, unit tests
sgtm/  web/   server-side GTM tag template, first-party browser tag
dashboards/   Looker Studio and Tableau specs
deploy/       Terraform (GCP), Prometheus
contracts/    OpenAPI, AsyncAPI, message schema
```
