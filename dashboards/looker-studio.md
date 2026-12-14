# Looker Studio: marketing dashboard

Audience: marketing team, daily use. Data: BigQuery `attrib_marts`. Create from the template with
`attrib looker-link --project <id> --template-report <report id>` (Linking API, 4 data sources).

## Data sources
| Alias | Table | Use |
|---|---|---|
| ds0 | fct_channel_daily | all daily charts |
| ds1 | rpt_model_comparison | model comparison page |
| ds2 | fct_cac_monthly | CAC trend |
| ds3 | rpt_markov_effects | Markov page |

## Calculated fields (ds0). Ratios always from sums.
- ROAS = `SUM(revenue) / SUM(spend)`
- CPA = `SUM(spend) / SUM(conversions)`
- CAC = `SUM(spend) / SUM(new_customers)`
- CTR = `SUM(clicks) / SUM(impressions)`

## Controls (every page)
- Date range on `day`, default last 28 days.
- Attribution model drop-down on `model`, default `markov`, single select. Without it, totals multiply by 7.
- Channel and campaign filters.

## Page 1: Overview
- Scorecards: spend, revenue, ROAS, conversions, CAC, each with change vs previous period.
- Time series: revenue and spend by day.
- Table: channel, spend, conversions, revenue, ROAS, CPA, CAC. Heatmap on ROAS.

## Page 2: Campaigns
- Table: platform, campaign_name, spend, clicks, CTR, conversions, ROAS. Filter `spend > 0`.
- Bar: ROAS by campaign, sorted.

## Page 3: Model comparison (ds1)
- Grouped bar: conversion_share by channel, one bar per model.
- Pivot: channel rows, model columns, conversions.

## Page 4: Markov (ds3)
- Bar: share by channel. Table: removal_effect, journeys, computed_at.
