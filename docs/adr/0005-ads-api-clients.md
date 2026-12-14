# 5. Ad platform APIs over REST with httpx

Date: 2026-12-14. Status: accepted.

## Options
| Option | For | Against |
|---|---|---|
| google-ads and facebook-business SDKs | official, typed | gRPC stack, large; harder to fake in tests |
| REST with httpx | small, same retry and timeout code for both, respx fakes | build requests by hand |

## Decision
REST. Google Ads API v26 `googleAds:searchStream` with GAQL, OAuth refresh token (token cached until 60 s before expiry).
Meta Marketing API v27.0 Insights at campaign level, `time_increment=1`, cursor paging, slow down above 75% of
`x-fb-ads-insights-throttle`, split the date range when Meta answers "too much data".

## Consequences
- Each run reloads a trailing window (Google 14 days, Meta 28) and replaces it, since platforms revise recent days.
- One failing account is reported and the rest still load.
- API versions are constants; bump them on each platform's deprecation schedule.

Sources: https://developers.google.com/google-ads/api/docs/release-notes, https://developers.facebook.com/docs/marketing-api/insights/best-practices
