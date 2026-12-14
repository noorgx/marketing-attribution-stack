{#- Paths for the Markov model. Each session belongs to the person's next conversion. Sessions after
    the last conversion form a path that did not convert. -#}

with assigned as (
    select
        s.user_key,
        s.session_key,
        s.session_start_ts,
        coalesce(s.channel, 'Unassigned') as channel,
        c.conversion_id
    from {{ ref('int_sessions') }} as s
    left join {{ ref('int_conversions') }} as c
        on c.user_key = s.user_key
       and c.conversion_ts >= s.session_start_ts
       and c.conversion_ts <= {{ dbt.dateadd('day', var('lookback_days'), 's.session_start_ts') }}
    qualify row_number() over (partition by s.session_key order by c.conversion_ts) = 1
)

select
    coalesce(conversion_id, 'open:' || user_key) as journey_id,
    user_key,
    conversion_id is not null as converted,
    max(conversion_id) as conversion_id,
    string_agg(channel, ' > ' order by session_start_ts, session_key) as path,
    count(*) as touches,
    min(session_start_ts) as first_touch_ts,
    max(session_start_ts) as last_touch_ts
from assigned
group by 1, 2, 3
