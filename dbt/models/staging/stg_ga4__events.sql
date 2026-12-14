{{
  config(
    materialized = 'incremental',
    incremental_strategy = 'insert_overwrite' if target.type == 'bigquery' else 'delete+insert',
    unique_key = none if target.type == 'bigquery' else 'event_day',
    partition_by = {'field': 'event_day', 'data_type': 'date'} if target.type == 'bigquery' else none,
    cluster_by = ['user_pseudo_id', 'event_name'] if target.type == 'bigquery' else none,
    on_schema_change = 'fail'
  )
}}

{#- One row per event, deduped on event_id. Incremental runs reread the last few days,
    because GA4 rewrites daily tables for up to 72 hours. -#}

with source as (
    select *
    from {{ source('ga4', 'events') }}
    where event_name is not null
    {% if is_incremental() %}
      and event_date >= (select {{ attrib.yyyymmdd(dbt.dateadd('day', -var('incremental_days'), 'max(event_day)')) }} from {{ this }})
      {% if target.type == 'bigquery' and var('ga4_events_table').endswith('*') %}
      and _table_suffix >= (select {{ attrib.yyyymmdd(dbt.dateadd('day', -var('incremental_days'), 'max(event_day)')) }} from {{ this }})
      {% endif %}
    {% endif %}
),

flat as (
    select
        coalesce(
            {{ attrib.ga4_param('event_id') }},
            {{ dbt.hash("user_pseudo_id || ':' || cast(event_timestamp as " ~ dbt.type_string() ~ ") || ':' || event_name") }}
        ) as event_id,
        {{ attrib.ts_from_micros('event_timestamp') }} as event_ts,
        event_name,
        user_id,
        user_pseudo_id,
        {{ attrib.ga4_param('ga_session_id', 'int_value') }} as ga_session_id,
        {{ attrib.ga4_param('page_location') }} as page_location,
        {{ attrib.ga4_param('page_referrer') }} as page_referrer,
        collected_traffic_source.manual_source as utm_source,
        collected_traffic_source.manual_medium as utm_medium,
        collected_traffic_source.manual_campaign_name as utm_campaign,
        collected_traffic_source.manual_campaign_id as utm_id,
        collected_traffic_source.gclid as gclid,
        session_traffic_source_last_click.google_ads_campaign.campaign_id as gads_campaign_id,
        coalesce(ecommerce.purchase_revenue, {{ attrib.ga4_param('value', 'double_value') }}) as revenue,
        {{ attrib.ga4_param('currency') }} as currency,
        coalesce(ecommerce.transaction_id, {{ attrib.ga4_param('transaction_id') }}) as transaction_id,
        device.category as device_category,
        stream_id
    from source
)

select
    *,
    cast(event_ts as date) as event_day
from flat
where true
qualify row_number() over (partition by event_id order by event_ts) = 1
