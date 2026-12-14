{# Default channel grouping, modelled on the GA4 default channel group rules (simplified).
   Inputs are the session's source, medium, the matched source category (search, social, video)
   and whether a Google click id was present. #}
{% macro channel_group(source, medium, category, has_gclid) -%}
case
  when {{ has_gclid }} then 'Paid Search'
  when {{ medium }} is not null and {{ attrib.regex_match('lower(' ~ medium ~ ')', '^(.*cp.*|ppc|retargeting|paid.*)$') }} then
    case
      when {{ category }} = 'search' then 'Paid Search'
      when {{ category }} = 'social' then 'Paid Social'
      when {{ category }} = 'video' then 'Paid Video'
      else 'Paid Other'
    end
  when lower({{ medium }}) in ('display', 'banner', 'expandable', 'interstitial', 'cpm') then 'Display'
  when lower({{ medium }}) in ('email', 'e-mail', 'e_mail', 'e mail') then 'Email'
  when lower({{ medium }}) = 'affiliate' then 'Affiliates'
  when {{ category }} = 'search' and ({{ medium }} is null or lower({{ medium }}) = 'organic') then 'Organic Search'
  when {{ category }} = 'social' and ({{ medium }} is null or lower({{ medium }}) in ('social', 'social-network', 'social-media', 'sm', 'social network', 'social media', 'referral')) then 'Organic Social'
  when {{ category }} = 'video' and ({{ medium }} is null or lower({{ medium }}) = 'referral') then 'Organic Video'
  when lower({{ medium }}) = 'referral' then 'Referral'
  when {{ source }} is null and {{ medium }} is null then 'Direct'
  else 'Unassigned'
end
{%- endmacro %}
