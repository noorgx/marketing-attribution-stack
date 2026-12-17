# Marketing Attribution Stack: server-side tracking to ROAS and CAC

Showcase project. Server-side tracking, ad spend from Google Ads and Meta, multi-touch attribution in SQL, ROAS and CAC for Looker Studio and Tableau. All numbers come from synthetic data and local runs, not from a client.

- **Collect:** first-party collector, 300 req/s with 0 errors, p95 19 ms.
- **Spend:** Google Ads API v26 and Meta Marketing API v27, daily.
- **Attribute:** 7 models in dbt, matching a Python reference to 1e-7.
- **Report:** ROAS and CAC marts, a cached JSON reports API, Looker Studio and Tableau specs.

![Credit by model: Paid Social 28.1% on first touch vs 13.1% on last touch](docs/screenshots/04-model-comparison.png)

## Results

Showcase, local machine, 20 CPUs.

| What | Result |
|---|---|
| Tests | 102 pass, plus 2 against the Pub/Sub and Firestore emulators |
| dbt | 35 data tests and 2 unit tests (hand-calculated credits, channel rules) |
| SQL vs Python reference | every credit of every model matches to 1e-7 |
| Pipeline, 500,000 users, 4.1 M events | 27.8 s (dbt 19.4 s + 8.3 s, Markov 0.2 s) |
| Collector, k6 300 req/s x 60 s, 5 events each | 0 errors, p50 2.4 ms, p95 19 ms, p99 46 ms |
| Local worker drain | 3,665 events/s into the lake |

Details: [bench/results.json](bench/results.json), [loadtest/results.md](loadtest/results.md).

Model choice moves credit (20,000 users, 90 days): Paid Social gets 28% of conversions on first touch and 13% on last touch.

Model choice moves credit (20,000 users, 90 days): Paid Social gets 28% of conversions on first touch and 13% on last touch.

## What testing found

Model choice moves credit: Paid Social gets 28.1% of conversions on first touch and 13.1% on last touch; Markov gives Paid Search 31.4%. No bug log is kept; the checks are in Results.

## How it works

- **Collect:** first-party collector (`POST /v1/events`) for the browser tag (`web/attrib.js`, sendBeacon) and for server-side GTM (`sgtm/attrib-forwarder.tpl`).
  - Validates each event, hashes email and phone (SHA-256, Meta rules), truncates IPs, applies Consent Mode v2.
  - Publishes to Pub/Sub. One subscription each for BigQuery, GA4 Measurement Protocol and Meta Conversions API.
- **Spend:** Google Ads API v26 (GAQL, searchStream) and Meta Marketing API v27 (Insights), daily, reloading a trailing window.
- **Model (dbt, BigQuery or DuckDB):** GA4 export shape in, sessions with GA4-style channel rules, identity stitching, 30-day lookback.
- **Attribute:** 7 models: first touch, last touch, last non-direct, linear, time decay, position based, Markov chain (removal effect).
- **Report:** `fct_channel_daily` and `fct_cac_monthly` for Looker Studio (marketing) and Tableau (leadership), plus a cached JSON reports API.

- Hexagonal modules: `domain/` (pure), `ports.py`, `app/` (use cases), `adapters/`, `http/`.
- Contracts: OpenAPI per service and an AsyncAPI file for the queue, generated from code (`contracts/`). CI fails if they drift.
- Reliability: Pub/Sub retries 10 s to 600 s, DLQ after 5 attempts, permanent errors go straight to the DLQ.
  - Delivery log in Firestore so GA4 gets each event once.
  - BigQuery insertId plus dedupe in staging.
  - Same semantics in a SQLite queue for local runs.
- Security: one service account per role, secrets in Secret Manager, API keys compared in constant time, Trivy and pip-audit in CI.
- Observability: JSON logs with request id, Prometheus metrics, OpenTelemetry traces (OTLP), alerts on DLQ, backlog and the 5xx SLO.
- Decisions: [docs/adr](docs/adr) (7 ADRs). Diagrams: [docs/diagrams](docs/diagrams) (9 pages, draw.io).

Layout:

```
src/attrib/   collector, worker, reports API, pipeline, adapters
dbt/          staging, intermediate, marts, tests, unit tests
sgtm/  web/   server-side GTM tag template, first-party browser tag
dashboards/   Looker Studio and Tableau specs
deploy/       Terraform (GCP), Prometheus
contracts/    OpenAPI, AsyncAPI, message schema
```

## Screenshots

Local run on the synthetic warehouse (20,000 users, 90 days).

<!-- gallery:screenshots:start -->
4 screenshots from local runs (showcase, not client data).

<table>
<tr><td width="50%" valign="top"><a href="docs/screenshots/01-dbt-dag.png"><img src="docs/screenshots/01-dbt-dag.png" alt="dbt lineage: GA4 events and ad spend to sessions, identity, touchpoints, 7 models, Markov, conservation tests"></a><br><sub>dbt lineage: GA4 events and ad spend to sessions, identity, touchpoints, 7 models, Markov, conservation tests</sub></td><td width="50%" valign="top"><a href="docs/screenshots/02-dbt-model.png"><img src="docs/screenshots/02-dbt-model.png" alt="fct_attribution in dbt docs"></a><br><sub>fct_attribution in dbt docs</sub></td></tr>
<tr><td width="50%" valign="top"><a href="docs/screenshots/03-report-api.png"><img src="docs/screenshots/03-report-api.png" alt="Reports API: channels report on the Markov model, key in a header, ETag + cache headers"></a><br><sub>Reports API: channels report on the Markov model, key in a header, ETag + cache headers</sub></td><td width="50%" valign="top"><a href="docs/screenshots/04-model-comparison.png"><img src="docs/screenshots/04-model-comparison.png" alt="Credit by model: Paid Social 28.1% on first touch vs 13.1% on last touch; Markov gives Paid Search 31.4%"></a><br><sub>Credit by model: Paid Social 28.1% on first touch vs 13.1% on last touch; Markov gives Paid Search 31.4%</sub></td></tr>
</table>
<!-- gallery:screenshots:end -->

## Architecture

<!-- gallery:architecture:start -->
Nine draw.io diagrams; source in `docs/diagrams/architecture.drawio`. Click for full size.

<table>
<tr><td width="33%" valign="top"><a href="docs/diagrams/1-context.png"><img src="docs/diagrams/1-context.png" alt="1. System context"></a><br><sub>1. System context</sub></td><td width="33%" valign="top"><a href="docs/diagrams/2-containers.png"><img src="docs/diagrams/2-containers.png" alt="2. Containers"></a><br><sub>2. Containers</sub></td><td width="33%" valign="top"><a href="docs/diagrams/3-deployment.png"><img src="docs/diagrams/3-deployment.png" alt="3. Deployment (GCP)"></a><br><sub>3. Deployment (GCP)</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/4-data-flow.png"><img src="docs/diagrams/4-data-flow.png" alt="4. Data flow"></a><br><sub>4. Data flow</sub></td><td width="33%" valign="top"><a href="docs/diagrams/5-sequence.png"><img src="docs/diagrams/5-sequence.png" alt="5. Sequence: event delivery"></a><br><sub>5. Sequence: event delivery</sub></td><td width="33%" valign="top"><a href="docs/diagrams/6-use-cases.png"><img src="docs/diagrams/6-use-cases.png" alt="6. Use cases"></a><br><sub>6. Use cases</sub></td></tr>
<tr><td width="33%" valign="top"><a href="docs/diagrams/7-modules.png"><img src="docs/diagrams/7-modules.png" alt="7. Modules"></a><br><sub>7. Modules</sub></td><td width="33%" valign="top"><a href="docs/diagrams/8-data-model.png"><img src="docs/diagrams/8-data-model.png" alt="8. ERD"></a><br><sub>8. ERD</sub></td><td width="33%" valign="top"><a href="docs/diagrams/9-state-machines.png"><img src="docs/diagrams/9-state-machines.png" alt="9. State machines"></a><br><sub>9. State machines</sub></td></tr>
</table>
<!-- gallery:architecture:end -->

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

## Cloud version

Terraform in `deploy/terraform`: Cloud Run, Pub/Sub, BigQuery, Firestore, Secret Manager, Scheduler, Monitoring. Steps: [docs/runbook.md](docs/runbook.md).

Cost (estimate, small site): About 100 to 150 USD a month on GCP. Most of it is the two always-on sGTM servers: 1 vCPU each with CPU always allocated, roughly 50 USD each at Cloud Run list prices. Without sGTM: Cloud Run, Pub/Sub, Firestore and BigQuery stay near free-tier levels below about 1 M events a month.

## Decisions

<!-- gallery:decisions:start -->
- [1. BigQuery in production, DuckDB locally, dbt for both](docs/adr/0001-warehouse-and-transforms.md)
- [2. Own collector next to server-side GTM](docs/adr/0002-server-side-collection.md)
- [3. Pub/Sub fan-out, one subscription per destination](docs/adr/0003-delivery-fan-out.md)
- [4. Seven attribution models, SQL rules plus Markov](docs/adr/0004-attribution-models.md)
- [5. Ad platform APIs over REST with httpx](docs/adr/0005-ads-api-clients.md)
- [6. Consent and personal data](docs/adr/0006-consent-and-pii.md)
- [7. Looker Studio for marketing, Tableau for leadership, same tables](docs/adr/0007-dashboards.md)
<!-- gallery:decisions:end -->

## Limits

- Looker Studio and Tableau dashboards need the owner's accounts: setup in `dashboards/`.
- All data is synthetic.
- Cost is an estimate, not a bill.
