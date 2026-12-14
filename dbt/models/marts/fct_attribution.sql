{{ config(tags=['needs_markov']) }}

{#- Credit per conversion, touchpoint and model, with revenue credit in the reporting currency.
    Markov: each channel in the path gets its removal-effect share, renormalised over the channels
    present, split evenly across that channel's touches. If no channel in the path has an effect,
    the conversion falls back to linear. -#}

with tp as (
    select * from {{ ref('int_touchpoints') }}
),

markov_share as (
    select channel, share from {{ source('attrib_raw', 'attribution_markov') }}
),

markov as (
    select
        tp.conversion_id,
        tp.touch_index,
        tp.n_touches,
        coalesce(m.share, 0) / count(*) over (partition by tp.conversion_id, tp.channel) as per_touch
    from tp
    left join markov_share as m on m.channel = tp.channel
),

markov_credit as (
    select
        conversion_id,
        touch_index,
        'markov' as model,
        round(
            case
                when sum(per_touch) over (partition by conversion_id) > 0
                    then per_touch / sum(per_touch) over (partition by conversion_id)
                else 1.0 / n_touches
            end, 8) as credit
    from markov
),

all_credit as (
    select conversion_id, touch_index, model, credit from {{ ref('int_attribution_rules') }}
    union all
    select conversion_id, touch_index, model, credit from markov_credit where credit > 0
)

select
    c.conversion_id,
    a.touch_index,
    a.model,
    a.credit,
    a.credit * c.revenue_reporting as revenue_credit,
    case when c.is_new_customer then a.credit else 0 end as new_customer_credit,
    c.conversion_ts,
    c.conversion_date,
    c.user_key,
    c.is_new_customer,
    tp.session_key,
    tp.session_start_ts,
    tp.channel,
    tp.source,
    tp.medium,
    tp.campaign_id,
    tp.campaign_name,
    tp.days_before
from all_credit as a
join {{ ref('int_conversions') }} as c on c.conversion_id = a.conversion_id
join tp on tp.conversion_id = a.conversion_id and tp.touch_index = a.touch_index
