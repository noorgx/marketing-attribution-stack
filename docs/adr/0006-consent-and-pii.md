# 6. Consent and personal data

Date: 2026-12-14. Status: accepted.

## Decision
- Consent Mode v2 fields on every event; missing means denied.
- Warehouse: only events with analytics consent are stored; IP kept only truncated (/24, /48). No email or phone ever stored.
- Full IP, user agent, hashed email and phone, fbc and fbp go on the queue only when ad_storage and ad_user_data are granted.
- Hashing (SHA-256) at the edge with Meta's normalisation rules; clear text never leaves the collector.
- GA4 forwarding needs analytics consent. Meta forwarding needs ad consent and a user agent.

## Consequences
- Attribution covers consented traffic only. Conversions from users who decline are missing from the marts, like in GA4 without modelling.
- `web/attrib.js` sets no cookies until analytics consent is granted.
