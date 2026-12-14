# 3. Pub/Sub fan-out, one subscription per destination

Date: 2026-12-14. Status: accepted.

## Context
- Three destinations (warehouse, GA4, Meta) fail independently. Meta throttling must not delay the warehouse.
- GA4 Measurement Protocol does not dedupe. Meta dedupes on event_name + event_id. BigQuery insertId dedupes for about a minute.

## Decision
- One topic, three push subscriptions to the worker, each with retry backoff 10 s to 600 s and a DLQ after 5 attempts.
- Errors split into retryable (timeout, 429, 5xx, throttle codes: 503 to Pub/Sub) and permanent (bad payload: DLQ at once, then ack).
- GA4: delivery log (Firestore, TTL 3 days) with claim, send, mark sent. A crash between send and mark can repeat one event; accepted.
- Warehouse: insertId = event_id, and staging dedupes on event_id for certain.
- Local mode: SQLite queue with the same lease, backoff, max attempts and DLQ semantics.

## Consequences
- At-least-once everywhere, exactly-once effect in the marts.
- Alerts on DLQ backlog and oldest unacked message age.

Sources: https://cloud.google.com/pubsub/docs/handling-failures, https://cloud.google.com/bigquery/docs/streaming-data-into-bigquery#dataconsistency
