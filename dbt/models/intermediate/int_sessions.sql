{#- One row per session with its traffic source and channel. The source comes from the first event
    in the session that carries traffic data (click id, utm, or an outside referrer). -#}

with events as (
    select
        e.*,
        i.user_key,
        e.user_pseudo_id || '-' || cast(coalesce(e.ga_session_id, 0) as {{ dbt.type_string() }}) as session_key,
        {{ attrib.url_host('e.page_referrer') }} as referrer_host,
        {{ attrib.url_host('e.page_location') }} as page_host,
        coalesce(e.gclid, {{ attrib.url_param('e.page_location', 'gclid') }}) as click_gclid
    from {{ ref('stg_ga4__events') }} as e
    join {{ ref('int_identity') }} as i using (user_pseudo_id)
),

bounds as (
    select
        session_key,
        min(user_key) as user_key,
        min(user_pseudo_id) as user_pseudo_id,
        min(event_ts) as session_start_ts,
        max(event_ts) as session_end_ts,
        count(*) as events,
        max(device_category) as device_category
    from events
    group by session_key
),

traffic as (
    select
        session_key,
        click_gclid,
        utm_source,
        utm_medium,
        utm_campaign,
        coalesce(utm_id, gads_campaign_id) as campaign_id,
        case when referrer_host is not null and referrer_host <> page_host then referrer_host end as referrer_host
    from events
    where click_gclid is not null
       or utm_source is not null or utm_medium is not null or utm_id is not null
       or (referrer_host is not null and referrer_host <> page_host)
    qualify row_number() over (partition by session_key order by event_ts) = 1
),

matched as (
    select
        t.*,
        coalesce(t.utm_source, t.referrer_host) as raw_source,
        cs.source as known_source,
        cs.category
    from traffic as t
    left join {{ ref('channel_sources') }} as cs
        on {{ attrib.source_matches('coalesce(t.utm_source, t.referrer_host)', 'cs.match') }}
    qualify row_number() over (partition by t.session_key order by length(cs.match) desc) = 1
),

classified as (
    select
        session_key,
        campaign_id,
        utm_campaign as campaign_name,
        case when click_gclid is not null then 'google' else coalesce(known_source, raw_source) end as source,
        case
            when click_gclid is not null then 'cpc'
            when utm_medium is not null then utm_medium
            when referrer_host is not null and category = 'search' then 'organic'
            when referrer_host is not null then 'referral'
        end as medium,
        category,
        click_gclid is not null as has_gclid
    from matched
)

select
    b.session_key,
    b.user_key,
    b.user_pseudo_id,
    b.session_start_ts,
    b.session_end_ts,
    b.events,
    b.device_category,
    c.source,
    c.medium,
    c.campaign_id,
    c.campaign_name,
    {{ attrib.channel_group('c.source', 'c.medium', 'c.category', 'coalesce(c.has_gclid, false)') }} as channel
from bounds as b
left join classified as c using (session_key)
