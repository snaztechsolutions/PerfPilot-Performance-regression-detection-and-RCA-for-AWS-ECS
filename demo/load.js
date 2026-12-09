import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

export const errorRate = new Rate('error_rate');
export const checkoutTime = new Trend('checkout_duration', true);

export const options = {
  vus: 10,
  duration: __ENV.DURATION || '25s',
  thresholds: {
    http_req_duration: ['p(95)<400'],
    error_rate: ['rate<0.05'],
  },
};

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8081';

export default function () {
  const data = http.get(`${BASE}/api/data`);
  check(data, { 'data 200': (r) => r.status === 200 });
  errorRate.add(data.status !== 200);

  const cart = http.get(`${BASE}/api/cart`);
  check(cart, { 'cart 200': (r) => r.status === 200 });
  errorRate.add(cart.status !== 200);

  const checkout = http.get(`${BASE}/api/checkout`);
  check(checkout, { 'checkout 200': (r) => r.status === 200 });
  errorRate.add(checkout.status !== 200);
  checkoutTime.add(checkout.timings.duration);

  sleep(0.1);
}
