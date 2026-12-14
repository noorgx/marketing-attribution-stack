-- Spend in the daily mart equals spend in staging, for every model.
{{ config(tags=['needs_markov']) }}

with src as (
    select sum(cost_reporting) as spend from {{ ref('stg_ads__spend') }}
),

per_model as (
    select model, sum(spend) as spend from {{ ref('fct_channel_daily') }} group by model
)

select p.model, p.spend, s.spend as expected
from per_model as p
cross join src as s
where abs(p.spend - s.spend) > 0.01
