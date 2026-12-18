import http from 'k6/http';
import { check, sleep } from 'k6';

// Provision at least 100 verified, funded accounts before the run. Supply their UUIDs
// as PAYLINK_ACCOUNT_IDS (comma-separated); do not run against production or real billers.
const accountIds = (__ENV.PAYLINK_ACCOUNT_IDS || '').split(',').map((x) => x.trim()).filter(Boolean);
const base = __ENV.PAYLINK_BASE_URL || 'http://localhost:8000';
const adminKey = __ENV.ADMIN_API_KEY || 'local-admin-key-change-me';

export const options = {
  scenarios: {
    payment_load: {
      executor: 'constant-arrival-rate',
      rate: 100,
      timeUnit: '1s',
      duration: '60s',
      preAllocatedVUs: 120,
      maxVUs: 300,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    checks: ['rate>0.99'],
  },
};

export function setup() {
  if (accountIds.length < 300) {
    throw new Error('Provide at least 300 verified, funded account UUIDs in PAYLINK_ACCOUNT_IDS.');
  }
  const response = http.get(`${base}/ready`);
  check(response, { 'API is ready': (r) => r.status === 200 });
  return { accountIds };
}

export default function (data) {
  const accountId = data.accountIds[(__VU - 1) % data.accountIds.length];
  const inquiry = http.post(
    `${base}/api/v1/inquiries`,
    JSON.stringify({ account_id: accountId, service_code: 'ELECTRICITY', customer_reference: `LOAD-${__VU}-${__ITER}` }),
    { headers: { 'Content-Type': 'application/json' } },
  );
  const inquiryOk = check(inquiry, { 'inquiry accepted': (r) => r.status === 201 });
  if (!inquiryOk) return;
  const payload = inquiry.json();
  const payment = http.post(
    `${base}/api/v1/payments`,
    JSON.stringify({ payer_account_id: accountId, inquiry_id: payload.id, idempotency_key: `LOAD-${__VU}-${__ITER}` }),
    { headers: { 'Content-Type': 'application/json' } },
  );
  check(payment, {
    'payment request accepted': (r) => r.status === 201,
    'payment reached a recognized outcome': (r) => r.status === 201 && ['COMPLETED', 'UNKNOWN', 'REJECTED', 'REFUNDED'].includes(r.json().status),
  });
  sleep(0.01);
}
