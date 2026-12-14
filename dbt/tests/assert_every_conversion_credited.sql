-- Each conversion gets credit under all seven models.
{{ config(tags=['needs_markov']) }}

select conversion_id, count(distinct model) as models
from {{ ref('fct_attribution') }}
group by conversion_id
having count(distinct model) <> 7
