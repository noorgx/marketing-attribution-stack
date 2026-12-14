{# Small cross-database helpers. BigQuery in production, DuckDB locally and in CI. #}

{% macro ga4_param(key, kind='string_value') -%}
  {{ return(adapter.dispatch('ga4_param', 'attrib')(key, kind)) }}
{%- endmacro %}

{% macro default__ga4_param(key, kind) -%}
  (select p.value.{{ kind }} from unnest(event_params) as p where p.key = '{{ key }}' limit 1)
{%- endmacro %}

{% macro duckdb__ga4_param(key, kind) -%}
  list_extract(list_filter(event_params, lambda p: p.key = '{{ key }}'), 1).value.{{ kind }}
{%- endmacro %}

{% macro ts_from_micros(col) -%}
  {{ return(adapter.dispatch('ts_from_micros', 'attrib')(col)) }}
{%- endmacro %}

{% macro default__ts_from_micros(col) -%} timestamp_micros({{ col }}) {%- endmacro %}

{% macro duckdb__ts_from_micros(col) -%} make_timestamp({{ col }}) {%- endmacro %}

{% macro regex_extract(expr, pattern) -%}
  {{ return(adapter.dispatch('regex_extract', 'attrib')(expr, pattern)) }}
{%- endmacro %}

{% macro default__regex_extract(expr, pattern) -%} regexp_extract({{ expr }}, r'{{ pattern }}') {%- endmacro %}

{% macro duckdb__regex_extract(expr, pattern) -%} nullif(regexp_extract({{ expr }}, '{{ pattern }}', 1), '') {%- endmacro %}

{% macro regex_match(expr, pattern) -%}
  {{ return(adapter.dispatch('regex_match', 'attrib')(expr, pattern)) }}
{%- endmacro %}

{% macro default__regex_match(expr, pattern) -%} regexp_contains({{ expr }}, r'{{ pattern }}') {%- endmacro %}

{% macro duckdb__regex_match(expr, pattern) -%} regexp_matches({{ expr }}, '{{ pattern }}') {%- endmacro %}

{% macro yyyymmdd(date_expr) -%}
  {{ return(adapter.dispatch('yyyymmdd', 'attrib')(date_expr)) }}
{%- endmacro %}

{% macro default__yyyymmdd(date_expr) -%} format_date('%Y%m%d', {{ date_expr }}) {%- endmacro %}

{% macro duckdb__yyyymmdd(date_expr) -%} strftime({{ date_expr }}, '%Y%m%d') {%- endmacro %}

{% macro url_param(url, name) -%}
  {{ attrib.regex_extract(url, '[?&]' ~ name ~ '=([^&#]*)') }}
{%- endmacro %}

{% macro url_host(url) -%}
  lower({{ attrib.regex_extract(url, '^[a-zA-Z]+://([^/:?#]+)') }})
{%- endmacro %}

{% macro source_matches(text, match) -%}
  strpos('.' || lower({{ text }}) || '.', '.' || {{ match }} || '.') > 0
{%- endmacro %}

{% macro safe_div(num, den) -%}
  ({{ num }}) / nullif({{ den }}, 0)
{%- endmacro %}

{% macro attribution_models() -%}
  {{ return(['first_touch', 'last_touch', 'last_non_direct', 'linear', 'time_decay', 'position_based', 'markov']) }}
{%- endmacro %}
