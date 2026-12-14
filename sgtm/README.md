# Server-side GTM

- Container: official image `gcr.io/cloud-tagging-10302018/gtm-cloud-image:stable` on Cloud Run (`deploy/terraform/run.tf`, min 2 instances, 1 vCPU, 512 MiB).
- `CONTAINER_CONFIG` comes from Secret Manager (`attrib-sgtm-container-config`). The value is copied from Tag Manager > Admin > Container settings.
- Flow: web gtag sends to the sGTM URL, the GA4 client parses it, two tags fire:
  1. GA4 tag (Google's own), to the GA4 property.
  2. `attrib-forwarder.tpl`, to the collector as the `sgtm` server stream (client IP and user agent passed through).
- Import: Templates > Tag Templates > New > menu > Import > `attrib-forwarder.tpl`.
- Consent: read from `x-ga-gcs`. `ad_user_data` follows `ad_storage`; `ad_personalization` is sent as denied.
