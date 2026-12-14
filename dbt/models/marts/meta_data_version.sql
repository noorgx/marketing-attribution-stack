{{ config(tags=['needs_markov']) }}

-- depends_on: {{ ref('fct_channel_daily') }}
-- depends_on: {{ ref('fct_cac_monthly') }}
{# One row. The reports API keys its cache on invocation_id, so a new build invalidates it. #}

select
    '{{ invocation_id }}' as invocation_id,
    {{ dbt.current_timestamp() }} as built_at
