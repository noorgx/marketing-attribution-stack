{{ config(tags=['needs_markov'], materialized='view') }}

{#- Share of conversions per channel under each model, over the whole period. -#}

with totals as (
    select model, channel, sum(conversions) as conversions, sum(revenue) as revenue, sum(spend) as spend
    from {{ ref('fct_channel_daily') }}
    group by 1, 2
)

select
    model,
    channel,
    conversions,
    revenue,
    spend,
    conversions / sum(conversions) over (partition by model) as conversion_share,
    {{ attrib.safe_div('revenue', 'spend') }} as roas
from totals
