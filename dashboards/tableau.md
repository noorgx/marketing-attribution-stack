# Tableau: leadership workbook

Audience: leadership, weekly and monthly. Same tables as Looker Studio.
- Live: BigQuery connector to `attrib_marts` (Tableau Cloud or Desktop).
- Offline or Tableau Public: `attrib export-tableau` writes `attribution.hyper` (5 tables).

## Calculated fields
- `ROAS` = `SUM([revenue]) / SUM([spend])`
- `CAC` = `SUM([spend]) / SUM([new_customers])`
- `Payback months` = `[CAC] / (SUM([revenue]) / SUM([new_customers]) / 12)` (rough, assumes yearly revenue per customer)
- Parameter `Model` (string list of the 7 models), filter `[model] = [Model]` on every sheet.

## Dashboard 1: Growth efficiency (fct_cac_monthly)
- KPI row: spend, new customers, CAC, ROAS for the selected month, change vs last month.
- Line: CAC by month per paid channel.
- Bar: spend vs revenue by channel, last 3 months.

## Dashboard 2: Where credit goes (rpt_model_comparison, rpt_markov_effects)
- Slope chart: channel conversion share, first touch vs markov vs last touch.
- Bar: Markov removal effect by channel.
- Text: one line per model on what it rewards.

## Dashboard 3: Budget view (fct_channel_daily)
- Scatter: campaign spend vs ROAS, size = conversions, colour = platform.
- Table: campaigns below ROAS 1.0 for the last 28 days.
