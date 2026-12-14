# Runbook

## Local
| Task | Command |
|---|---|
| Start collector, worker, reports API, Prometheus | `docker compose up --build` |
| Synthetic data (90 days) | `docker compose run --rm pipeline attrib synth --users 20000` |
| Daily pipeline | `docker compose run --rm pipeline` |
| Without Docker | `uv sync --all-extras`, then `uv run attrib synth`, `uv run attrib pipeline --skip-spend` |
| Dead letters | `uv run attrib dead-letters`, retry with `--requeue` |
| Merge small event files | `uv run attrib compact --days 3` (daily, after midnight UTC) |
| Tableau extract | `uv run attrib export-tableau` |

DuckDB allows one writer. During `attrib pipeline` the reports API answers 503 with Retry-After 30.

## Production (GCP)
1. `terraform apply` in `deploy/terraform` (tfvars from `terraform.tfvars.example`).
2. Add secret versions: `gcloud secrets versions add attrib-stream-keys --data-file=-` and the same for each secret in `secrets.tf`.
3. Push the image to the Artifact Registry output `registry`, set `image`, apply again.
4. Link GA4 to BigQuery (daily export), grant the pipeline service account read on `analytics_<id>`, set dbt vars `ga4_dataset` and `ga4_events_table: events_*`.

## Alerts and what to do
| Alert | Check | Fix |
|---|---|---|
| Messages in DLQ | pull `events-dlq-inspect`, read the `destination` and `error` attributes | bad payload: fix the sender; token expired: rotate the secret; then republish to `events` |
| Push backlog > 15 min | worker logs for 503 per destination | Meta throttling clears itself; GA4 or BigQuery outage: wait, Pub/Sub keeps 24 h |
| Collector 5xx > 0.1% | `attrib_events_total{outcome="queue_error"}` | Pub/Sub publish failing: check quota and IAM `pubsub.publisher` |
| Pipeline job failed | Cloud Run job logs, `pipeline_step` lines | spend errors do not stop dbt; dbt test failure: read the failing test, fix data or model, rerun the job |

## Token rotation
- Google Ads refresh tokens stop working if unused for 6 months or when the user revokes access: create a new one, add a secret version.
- Meta system user tokens: rotate yearly; Graph API version bumps go in `adapters/meta_*.py` (`API_VERSION`).

## Backfill
`attrib ingest-spend --start 2026-01-01 --end 2026-06-30` (chunks of 31 days), then `attrib pipeline --skip-spend`.
dbt: `dbt build --full-refresh --select stg_ga4__events+` after a GA4 backfill.
