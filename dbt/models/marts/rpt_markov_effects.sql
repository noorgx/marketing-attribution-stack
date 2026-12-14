{{ config(tags=['needs_markov'], materialized='view') }}

select channel, removal_effect, share, conversion_probability, journeys, computed_at
from {{ source('attrib_raw', 'attribution_markov') }}
