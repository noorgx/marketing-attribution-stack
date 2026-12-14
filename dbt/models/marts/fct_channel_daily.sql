{{ config(tags=['needs_markov']) }}

{#- Grain: day, model, channel, campaign. Spend is repeated for every model so each model's rows add
    up on their own. Ratios (ROAS, CPA, CAC) are computed from sums in the BI tools, never averaged. -#}

with attributed as (
    select
        conversion_date as day,
        model,
        channel,
        campaign_id,
        sum(credit) as conversions,
        sum(revenue_credit) as revenue,
        sum(new_customer_credit) as new_customers
    from {{ ref('fct_attribution') }}
    group by 1, 2, 3, 4
),

spend as (
    select
        spend_date as day,
        channel,
        campaign_id,
        sum(cost_reporting) as spend,
        sum(clicks) as clicks,
        sum(impressions) as impressions
    from {{ ref('stg_ads__spend') }}
    group by 1, 2, 3
),

models as (
    {% for m in attrib.attribution_models() %}
    select '{{ m }}' as model {% if not loop.last %}union all{% endif %}
    {% endfor %}
),

spend_by_model as (
    select s.*, m.model from spend as s cross join models as m
),

joined as (
    select
        coalesce(a.day, s.day) as day,
        coalesce(a.model, s.model) as model,
        coalesce(a.channel, s.channel) as channel,
        coalesce(a.campaign_id, s.campaign_id) as campaign_id,
        coalesce(s.spend, 0) as spend,
        coalesce(s.clicks, 0) as clicks,
        coalesce(s.impressions, 0) as impressions,
        coalesce(a.conversions, 0) as conversions,
        coalesce(a.revenue, 0) as revenue,
        coalesce(a.new_customers, 0) as new_customers
    from attributed as a
    full outer join spend_by_model as s
        on s.day = a.day and s.model = a.model and s.channel = a.channel and s.campaign_id = a.campaign_id
)

select
    j.*,
    d.platform,
    coalesce(d.campaign_name, '(none)') as campaign_name
from joined as j
left join {{ ref('dim_campaign') }} as d on d.campaign_id = j.campaign_id
