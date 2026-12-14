{#- Sessions that can get credit for a conversion: same person, started at or before the conversion,
    within the lookback window. The converting session is always one of them. -#}

with pairs as (
    select
        c.conversion_id,
        c.conversion_ts,
        s.session_key,
        s.session_start_ts,
        coalesce(s.channel, 'Unassigned') as channel,
        s.source,
        s.medium,
        s.campaign_id,
        s.campaign_name
    from {{ ref('int_conversions') }} as c
    join {{ ref('int_sessions') }} as s
        on s.user_key = c.user_key
       and s.session_start_ts <= c.conversion_ts
       and s.session_start_ts >= {{ dbt.dateadd('day', -var('lookback_days'), 'c.conversion_ts') }}
),

-- A conversion whose session is missing (no ga_session_id) still gets one Unassigned touch.
orphans as (
    select
        c.conversion_id, c.conversion_ts, c.session_key, c.conversion_ts as session_start_ts,
        'Unassigned' as channel,
        cast(null as {{ dbt.type_string() }}) as source,
        cast(null as {{ dbt.type_string() }}) as medium,
        cast(null as {{ dbt.type_string() }}) as campaign_id,
        cast(null as {{ dbt.type_string() }}) as campaign_name
    from {{ ref('int_conversions') }} as c
    where not exists (select 1 from pairs as p where p.conversion_id = c.conversion_id)
),

touches as (
    select * from pairs
    union all
    select * from orphans
)

select
    conversion_id,
    row_number() over (partition by conversion_id order by session_start_ts, session_key) as touch_index,
    count(*) over (partition by conversion_id) as n_touches,
    session_key,
    session_start_ts,
    channel,
    source,
    medium,
    campaign_id,
    campaign_name,
    {{ dbt.datediff('session_start_ts', 'conversion_ts', 'second') }} / 86400.0 as days_before
from touches
