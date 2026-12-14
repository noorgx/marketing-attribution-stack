{#- Purchases, one row per transaction. Revenue in the reporting currency. -#}

with purchases as (
    select
        coalesce(e.transaction_id, e.event_id) as conversion_id,
        e.event_id,
        e.event_ts as conversion_ts,
        i.user_key,
        e.user_pseudo_id || '-' || cast(coalesce(e.ga_session_id, 0) as {{ dbt.type_string() }}) as session_key,
        coalesce(e.revenue, 0) as revenue,
        coalesce(e.currency, '{{ var("reporting_currency") }}') as currency
    from {{ ref('stg_ga4__events') }} as e
    join {{ ref('int_identity') }} as i using (user_pseudo_id)
    where e.event_name = 'purchase'
    qualify row_number() over (partition by coalesce(e.transaction_id, e.event_id) order by e.event_ts) = 1
)

select
    p.conversion_id,
    p.event_id,
    p.conversion_ts,
    cast(p.conversion_ts as date) as conversion_date,
    p.user_key,
    p.session_key,
    p.revenue,
    p.currency,
    p.revenue * coalesce(fx.rate_to_reporting, 1) as revenue_reporting,
    row_number() over (partition by p.user_key order by p.conversion_ts, p.conversion_id) = 1 as is_new_customer
from purchases as p
left join {{ ref('fx_rates') }} as fx on fx.currency = p.currency
