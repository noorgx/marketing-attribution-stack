# 4. Seven attribution models, SQL rules plus Markov

Date: 2026-12-14. Status: accepted.

## Context
GA4 removed first touch, linear, time decay and position based models in 2023. Clients still ask for them, and want to see how much the model choice moves budget.

## Decision
- Rules in SQL (`int_attribution_rules`): first touch, last touch, last non-direct, linear, time decay (half-life 7 days), position based (40/20/40).
- Data-driven: first-order Markov chain with removal effects, in Python (numpy, absorbing chain solve), on aggregated paths from `int_journeys`. Per conversion, each channel gets its share renormalised over the channels in its path.
- Lookback 30 days. Identity: every device id maps to its latest user_id, so pre-login and cross-device sessions join.
- Python reference (`domain/attribution.py`) is the spec. A test checks every SQL credit against it.

## Options not taken
- Shapley values: exact cost grows with 2^channels; Markov gives similar rankings at this size.
- Higher-order Markov: needs far more paths per state; first order is the common default.

## Consequences
- Every model hands out exactly the conversions and revenue that exist (tested in dbt and pytest).
- Markov shares are channel-level, not campaign-level.
