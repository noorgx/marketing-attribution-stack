___INFO___

{
  "type": "TAG",
  "id": "cvt_temp_public_id",
  "version": 1,
  "securityGroups": [],
  "displayName": "attrib collector forwarder",
  "categories": ["ANALYTICS", "CONVERSIONS"],
  "brand": { "id": "attrib", "displayName": "attrib" },
  "description": "Forwards events parsed by the GA4 client to the attrib collector (server stream). Passes the original client IP and user agent, and Consent Mode state.",
  "containerContexts": ["SERVER"]
}


___TEMPLATE_PARAMETERS___

[
  { "type": "TEXT", "name": "collectorUrl", "displayName": "Collector URL", "simpleValueType": true,
    "valueValidators": [{ "type": "NON_EMPTY" }, { "type": "REGEX", "args": ["^https://.+/v1/events$"] }],
    "help": "https://<collector>/v1/events" },
  { "type": "TEXT", "name": "streamKey", "displayName": "Server stream key", "simpleValueType": true,
    "valueValidators": [{ "type": "NON_EMPTY" }] },
  { "type": "TEXT", "name": "timeoutMs", "displayName": "Timeout (ms)", "simpleValueType": true, "defaultValue": "3000" }
]


___SANDBOXED_JS_FOR_SERVER___

const getAllEventData = require('getAllEventData');
const sendHttpRequest = require('sendHttpRequest');
const JSON = require('JSON');
const getTimestampMillis = require('getTimestampMillis');
const generateRandom = require('generateRandom');
const makeInteger = require('makeInteger');
const makeNumber = require('makeNumber');
const logToConsole = require('logToConsole');

const ev = getAllEventData();

// x-ga-gcs is "G1" + ad_storage + analytics_storage, each 1 (granted) or 0 (denied).
const gcs = ev['x-ga-gcs'] || 'G100';
const state = (c) => (c === '1' ? 'granted' : 'denied');
const adStorage = state(gcs.charAt(2));
const analytics = state(gcs.charAt(3));

const params = {};
const skip = ['event_name', 'client_id', 'user_id', 'ga_session_id', 'page_location', 'page_referrer', 'page_title',
  'value', 'currency', 'transaction_id', 'ip_override', 'user_agent', 'event_id', 'items', 'user_data'];
for (const key in ev) {
  const v = ev[key];
  const t = typeof v;
  if (skip.indexOf(key) < 0 && key.indexOf('x-') !== 0 && (t === 'string' || t === 'number' || t === 'boolean')) {
    if (key.charAt(0) !== '_' && key.indexOf('ga_') !== 0 && key.indexOf('google_') !== 0) params[key] = v;
  }
}

const event = {
  event_id: ev.event_id || (ev.client_id + '-' + getTimestampMillis() + '-' + generateRandom(100000, 999999)),
  name: ev.event_name,
  client_id: ev.client_id,
  user_id: ev.user_id,
  session_id: ev.ga_session_id ? makeInteger(ev.ga_session_id) : undefined,
  timestamp_ms: getTimestampMillis(),
  page_location: ev.page_location,
  page_referrer: ev.page_referrer,
  page_title: ev.page_title,
  params: params,
  consent: { analytics_storage: analytics, ad_storage: adStorage, ad_user_data: adStorage, ad_personalization: 'denied' },
  client_ip: ev.ip_override,
  client_user_agent: ev.user_agent
};
if (ev.value !== undefined && ev.currency) {
  event.ecommerce = { value: makeNumber(ev.value), currency: ev.currency, transaction_id: ev.transaction_id };
}
if (ev.user_data && adStorage === 'granted') {
  event.user_data = { email: ev.user_data.email_address, phone: ev.user_data.phone_number };
}

sendHttpRequest(data.collectorUrl, (statusCode) => {
  if (statusCode >= 200 && statusCode < 300) {
    data.gtmOnSuccess();
  } else {
    logToConsole('attrib collector returned ' + statusCode);
    data.gtmOnFailure();
  }
}, {
  method: 'POST',
  headers: { 'content-type': 'application/json', 'x-stream-key': data.streamKey },
  timeout: makeInteger(data.timeoutMs || 3000)
}, JSON.stringify({ events: [event] }));


___SERVER_PERMISSIONS___

[
  { "instance": { "key": { "publicId": "read_event_data", "versionId": "1" },
      "param": [{ "key": "eventDataAccess", "value": { "type": 1, "string": "any" } }] }, "isRequired": true },
  { "instance": { "key": { "publicId": "send_http", "versionId": "1" },
      "param": [{ "key": "allowedUrls", "value": { "type": 1, "string": "any" } }] }, "isRequired": true },
  { "instance": { "key": { "publicId": "logging", "versionId": "1" },
      "param": [{ "key": "environments", "value": { "type": 1, "string": "debug" } }] }, "isRequired": true }
]


___TESTS___

scenarios: []
