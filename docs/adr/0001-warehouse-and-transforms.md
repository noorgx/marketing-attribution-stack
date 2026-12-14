# 1. BigQuery in production, DuckDB locally, dbt for both

Date: 2026-12-14. Status: accepted.

## Context
- GA4 exports raw events only to BigQuery (`events_YYYYMMDD`). Clients already have it.
- Tests and demos need the same SQL without a cloud account.

## Options
| Option | For | Against |
|---|---|---|
| dbt on BigQuery + DuckDB | one model set, unit tests, docs, lineage; dbt-duckdb reads Parquet | two dialects to cover |
| Dataform | native to BigQuery, free | BigQuery only, no local run |
| Plain SQL scripts | no tool | no tests, no dependency graph |

## Decision
dbt 1.12. dbt-bigquery for production, dbt-duckdb 1.11 over a Parquet lake locally and in CI.
Dialect gaps live in `dbt/macros/cross_db.sql` (adapter.dispatch); dbt's own cross-db macros cover dates.

## Consequences
- CI runs the full model set and tests on DuckDB. BigQuery is checked by `dbt parse` only until a project exists (todo).
- Raw tables keep the GA4 export column names and nesting, so the models run on a real export unchanged.

Sources: https://docs.getdbt.com/docs/build/unit-tests, https://github.com/duckdb/dbt-duckdb, https://support.google.com/analytics/answer/7029846
