{#- Ad spend in the reporting currency. Campaign ids are strings on every platform. -#}

select
    s.platform,
    s.account_id,
    cast(s.campaign_id as {{ dbt.type_string() }}) as campaign_id,
    s.campaign_name,
    cast(s.date as date) as spend_date,
    s.currency,
    cast(s.cost as {{ dbt.type_float() }}) as cost,
    cast(s.cost as {{ dbt.type_float() }}) * fx.rate_to_reporting as cost_reporting,
    s.impressions,
    s.clicks,
    s.platform_conversions,
    case s.platform when 'google_ads' then 'Paid Search' when 'meta_ads' then 'Paid Social' else 'Paid Other' end as channel
from {{ source('attrib_raw', 'ad_spend') }} as s
left join {{ ref('fx_rates') }} as fx on fx.currency = s.currency
