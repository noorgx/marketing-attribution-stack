// Collector load test. k6 run -e BASE=http://localhost:8080 -e KEY=pk_web_local_example loadtest/k6.js
import http from 'k6/http';
import { check } from 'k6';
import { uuidv4 } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js';

const BASE = __ENV.BASE || 'http://localhost:8080';
const KEY = __ENV.KEY || 'pk_web_local_example';
const BATCH = Number(__ENV.BATCH || 5);

export const options = {
  scenarios: {
    steady: { executor: 'constant-arrival-rate', rate: Number(__ENV.RATE || 300), timeUnit: '1s', duration: '60s', preAllocatedVUs: 50, maxVUs: 200 },
  },
  thresholds: { http_req_failed: ['rate<0.001'], http_req_duration: ['p(95)<100'] },
};

export default function () {
  const now = Date.now();
  const client = `${Math.floor(Math.random() * 1e9)}.${Math.floor(now / 1000)}`;
  const events = [];
  for (let i = 0; i < BATCH; i++) {
    events.push({
      event_id: uuidv4(), name: i === BATCH - 1 && Math.random() < 0.05 ? 'purchase' : 'page_view', client_id: client,
      session_id: Math.floor(now / 1000), timestamp_ms: now,
      page_location: 'https://shop.example.com/?utm_source=facebook&utm_medium=paid_social&utm_id=120210000000000001',
      consent: { analytics_storage: 'granted', ad_storage: 'granted', ad_user_data: 'granted', ad_personalization: 'denied' },
    });
  }
  const res = http.post(`${BASE}/v1/events`, JSON.stringify({ events }), {
    headers: { 'content-type': 'application/json', 'x-stream-key': KEY, 'user-agent': 'k6 Mozilla/5.0 Chrome/140.0' },
  });
  check(res, { '202': (r) => r.status === 202 });
}
