# 2. Own collector next to server-side GTM

Date: 2026-12-14. Status: accepted.

## Context
- Browser tags lose data to blockers and ITP. Meta wants server events (Conversions API) with event_id dedupe.
- Raw events should land in the warehouse even when GA4 sampling, thresholds or consent modelling change what GA4 shows.

## Options
| Option | For | Against |
|---|---|---|
| sGTM only | standard, marketers manage tags | no control over retries, dedupe or storage; vendor tags per destination |
| Own collector only | full control, tests | marketers lose the GTM UI |
| sGTM + forwarder tag to own collector | marketers keep GTM; collector handles warehouse, CAPI, retries | two services |

## Decision
Both. sGTM (official image on Cloud Run) runs the GA4 tag and a custom tag (`sgtm/attrib-forwarder.tpl`) that
posts to the collector as a trusted server stream. Sites without sGTM use `web/attrib.js` directly.

## Consequences
- The collector is the one place for consent rules, hashing and idempotency.
- Server streams may pass the client's IP and user agent; browser streams may not.

Sources: https://developers.google.com/tag-platform/tag-manager/server-side/cloud-run-setup-guide, https://developers.facebook.com/docs/marketing-api/conversions-api/deduplicate-pixel-and-server-events
