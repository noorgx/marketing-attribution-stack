{{ config(tags=['needs_markov']) }}

select
    {{ dbt.date_trunc('month', 'day') }} as month,
    model,
    channel,
    sum(spend) as spend,
    sum(new_customers) as new_customers,
    sum(conversions) as conversions,
    sum(revenue) as revenue,
    {{ attrib.safe_div('sum(spend)', 'sum(new_customers)') }} as cac,
    {{ attrib.safe_div('sum(revenue)', 'sum(spend)') }} as roas
from {{ ref('fct_channel_daily') }}
group by 1, 2, 3
