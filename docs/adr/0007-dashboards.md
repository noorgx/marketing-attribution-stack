# 7. Looker Studio for marketing, Tableau for leadership, same tables

Date: 2026-12-14. Status: accepted.

## Decision
- Both tools read the same marts (`fct_channel_daily`, `fct_cac_monthly`, `rpt_*`), so numbers match.
- Ratios (ROAS, CPA, CAC) are calculated fields from sums in each tool, never stored averages.
- Looker Studio: Linking API URL copies a template report onto a client's project in one click.
- Tableau: live BigQuery connection, or a `.hyper` extract (`attrib export-tableau`) for Tableau Public.
- A reports API serves the same queries as JSON with cache-aside (key includes the dbt invocation id) and ETags.

## Consequences
- Templates need accounts to build; specs in `dashboards/*.md`.
