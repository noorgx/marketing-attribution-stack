{#- Campaigns seen in spend or in traffic. Join key convention: utm_id = the ad platform's campaign id
    (ValueTrack {campaignid} on Google, {{campaign.id}} on Meta). -#}

with spend as (
    select
        platform,
        account_id,
        campaign_id,
        campaign_name,
        channel
    from {{ ref('stg_ads__spend') }}
    qualify row_number() over (partition by platform, campaign_id order by spend_date desc) = 1
),

traffic as (
    select campaign_id, max(campaign_name) as campaign_name, max(channel) as channel
    from {{ ref('int_sessions') }}
    where campaign_id is not null
    group by campaign_id
)

select
    coalesce(s.campaign_id, t.campaign_id) as campaign_id,
    s.platform,
    s.account_id,
    coalesce(s.campaign_name, t.campaign_name) as campaign_name,
    coalesce(s.channel, t.channel) as channel,
    s.campaign_id is not null as has_spend,
    t.campaign_id is not null as has_traffic
from spend as s
full outer join traffic as t on t.campaign_id = s.campaign_id
