{#- Maps every device id (user_pseudo_id) to one person key. A device that ever logged in maps to its
    latest user_id, so sessions before login and on other devices join the same journey. -#}

with logins as (
    select user_pseudo_id, user_id
    from {{ ref('stg_ga4__events') }}
    where user_id is not null
    qualify row_number() over (partition by user_pseudo_id order by event_ts desc) = 1
),

devices as (
    select distinct user_pseudo_id from {{ ref('stg_ga4__events') }}
)

select
    d.user_pseudo_id,
    coalesce('u:' || l.user_id, 'd:' || d.user_pseudo_id) as user_key,
    l.user_id is not null as is_known
from devices as d
left join logins as l using (user_pseudo_id)
