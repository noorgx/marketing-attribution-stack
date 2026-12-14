{#- Rule-based credit per touchpoint. Spec and reference code: src/attrib/domain/attribution.py.
    Only rows with credit > 0 are kept. Credits are rounded to 8 places. -#}

with t as (
    select
        conversion_id,
        touch_index,
        n_touches,
        channel,
        days_before,
        coalesce(
            max(case when channel <> 'Direct' then touch_index end) over (partition by conversion_id),
            n_touches
        ) as last_non_direct_index,
        pow(2.0, -days_before / {{ var('half_life_days') }}) as decay_weight
    from {{ ref('int_touchpoints') }}
),

w as (
    select *, sum(decay_weight) over (partition by conversion_id) as decay_total from t
),

credits as (
    select conversion_id, touch_index, 'first_touch' as model, case when touch_index = 1 then 1.0 else 0.0 end as credit from w
    union all
    select conversion_id, touch_index, 'last_touch', case when touch_index = n_touches then 1.0 else 0.0 end from w
    union all
    select conversion_id, touch_index, 'last_non_direct', case when touch_index = last_non_direct_index then 1.0 else 0.0 end from w
    union all
    select conversion_id, touch_index, 'linear', 1.0 / n_touches from w
    union all
    select conversion_id, touch_index, 'time_decay', decay_weight / decay_total from w
    union all
    select
        conversion_id,
        touch_index,
        'position_based',
        case
            when n_touches = 1 then 1.0
            when n_touches = 2 then 0.5
            when touch_index = 1 or touch_index = n_touches then 0.4
            else 0.2 / (n_touches - 2)
        end
    from w
)

select conversion_id, touch_index, model, round(credit, 8) as credit
from credits
where credit > 0
