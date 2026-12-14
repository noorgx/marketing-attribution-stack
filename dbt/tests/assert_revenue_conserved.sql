-- Every model hands out exactly the revenue of the conversions, no more, no less.
{{ config(tags=['needs_markov']) }}

with conv as (
    select sum(revenue_reporting) as revenue from {{ ref('int_conversions') }}
),

per_model as (
    select model, sum(revenue_credit) as revenue from {{ ref('fct_attribution') }} group by model
)

select p.model, p.revenue, c.revenue as expected
from per_model as p
cross join conv as c
where abs(p.revenue - c.revenue) > 0.000001 * c.revenue + 0.01
