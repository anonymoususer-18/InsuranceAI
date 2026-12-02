#!/usr/bin/env node
// End-to-end smoke test through the API gateway against a RUNNING stack (npm run dev / docker compose).
// Drives the real business flow across all 6 services and checks key security properties.
//
//   node harness/smoke.mjs [--base http://localhost:8080]
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import { ROOT, dim, green, loadDotEnv, red, services } from './lib.mjs';

const args = process.argv.slice(2);
const BASE = args.includes('--base') ? args[args.indexOf('--base') + 1] : (process.env.GATEWAY_URL ?? 'http://localhost:8080');
const env = { ...loadDotEnv(), ...process.env };
const ADMIN = { email: env.ADMIN_EMAIL ?? 'admin@example.com', password: env.ADMIN_PASSWORD ?? 'dev-only-Admin@12345' };

async function call(method, url, { token, body, headers = {} } = {}) {
  const res = await fetch(`${BASE}${url}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      'X-Request-ID': `smoke-${Date.now()}`,
      ...headers,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(10_000),
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  return { status: res.status, data };
}

class SmokeError extends Error {}
function expect(cond, message) {
  if (!cond) throw new SmokeError(message);
}
function expectStatus(res, status, what) {
  expect(res.status === status, `${what}: expected HTTP ${status}, got ${res.status} ${JSON.stringify(res.data)}`);
}

const results = [];
const ctx = {};
async function step(name, fn) {
  const t = Date.now();
  try {
    const note = await fn();
    results.push({ name, ok: true, ms: Date.now() - t, note: note ?? '' });
    console.log(`${green('PASS')} ${name} ${dim(note ?? '')}`);
  } catch (err) {
    results.push({ name, ok: false, ms: Date.now() - t, note: err.message });
    console.log(`${red('FAIL')} ${name}\n     ${err.message}`);
  }
}

const stamp = Date.now();
const password = 'Sm0ke!Test#2026';
const insured = { full_name: 'Smoke Tester', date_of_birth: '1990-05-17', email: `smoke${stamp}@example.com`, phone: '9876543210' };

console.log(dim(`Smoke testing ${BASE}\n`));

const TOTAL = services.python_services.length;
await step(`gateway reports all ${TOTAL} services healthy`, async () => {
  const res = await call('GET', '/api/health');
  expectStatus(res, 200, 'health');
  const up = Object.entries(res.data.services).filter(([, s]) => s === 'up');
  expect(up.length === TOTAL, `only ${up.length}/${TOTAL} up: ${JSON.stringify(res.data.services)}`);
  return `${up.length}/${TOTAL} up`;
});

await step('auth: register + me', async () => {
  const reg = await call('POST', '/api/auth/register', { body: { email: insured.email, password, full_name: 'Smoke Tester', phone: '9876543210' } });
  expectStatus(reg, 201, 'register');
  ctx.token = reg.data.access_token;
  const me = await call('GET', '/api/auth/me', { token: ctx.token });
  expectStatus(me, 200, 'me');
  expect(me.data.role === 'customer', 'new users must be customers');
  return me.data.email;
});

await step('catalog: 4 categories with plans', async () => {
  const res = await call('GET', '/api/catalog/categories');
  expectStatus(res, 200, 'categories');
  expect(res.data.length === 4 && res.data.every((c) => c.plan_count > 0), 'every category needs plans');
  return res.data.map((c) => `${c.key}:${c.plan_count}`).join(' ');
});

await step('quote: health comparison sorted by premium', async () => {
  const res = await call('POST', '/api/quotes', {
    token: ctx.token,
    body: { category: 'health', details: { member_ages: [34, 31, 5], sum_insured: 1000000, city_tier: 1 } },
  });
  expectStatus(res, 201, 'quote');
  const totals = res.data.offers.map((o) => o.total_premium);
  expect(totals.length >= 2, 'expected at least 2 offers');
  expect(totals.every((t, i) => i === 0 || totals[i - 1] <= t), 'offers not sorted');
  ctx.quote = res.data;
  return `${totals.length} offers, cheapest ₹${totals[0]}, ${res.data.ineligible.length} ineligible`;
});

await step('quote: all categories price correctly', async () => {
  const bodies = [
    { category: 'life', details: { age: 30, cover_amount: 10000000, term_years: 30, annual_income: 1500000 } },
    { category: 'motor', details: { registration_number: 'MH12AB1234', vehicle_value: 650000, vehicle_age_years: 2, engine_cc: 1197, ncb_percent: 20, zero_depreciation: true } },
    { category: 'travel', details: { destination: 'europe', trip_days: 10, traveller_ages: [34, 32], sum_insured: 5000000 } },
  ];
  const counts = [];
  for (const body of bodies) {
    const res = await call('POST', '/api/quotes', { body });
    expectStatus(res, 201, `${body.category} quote`);
    expect(res.data.offers.length > 0, `${body.category}: no offers`);
    counts.push(`${body.category}:${res.data.offers.length}`);
  }
  return counts.join(' ');
});

await step('policy: buy cheapest offer (price from server)', async () => {
  const offer = ctx.quote.offers[0];
  const res = await call('POST', '/api/policies', { token: ctx.token, body: { quote_id: ctx.quote.id, offer_id: offer.id, insured } });
  expectStatus(res, 201, 'buy');
  expect(res.data.status === 'PENDING_PAYMENT', `status ${res.data.status}`);
  expect(res.data.premium === offer.total_premium, 'premium differs from quote');
  ctx.policy = res.data;
  return res.data.policy_number;
});

await step('security: client cannot set the price', async () => {
  const offer = ctx.quote.offers[1];
  const res = await call('POST', '/api/policies', { token: ctx.token, body: { quote_id: ctx.quote.id, offer_id: offer.id, insured, premium: 1 } });
  expectStatus(res, 422, 'tampered buy');
});

await step('security: gateway blocks /internal routes', async () => {
  const direct = await call('POST', `/internal/policies/${ctx.policy.id}/activate`, { body: { payment_id: 'x' } });
  const traversal = await call('POST', `/api/policies/..%2F..%2Finternal/policies/${ctx.policy.id}/activate`, { body: { payment_id: 'x' } });
  expectStatus(direct, 404, 'direct internal');
  expectStatus(traversal, 404, 'encoded traversal');
});

await step('security: other users cannot read the policy', async () => {
  const other = await call('POST', '/api/auth/register', { body: { email: `other${stamp}@example.com`, password, full_name: 'Other User' } });
  expectStatus(other, 201, 'register other');
  ctx.otherToken = other.data.access_token;
  const res = await call('GET', `/api/policies/${ctx.policy.id}`, { token: ctx.otherToken });
  expectStatus(res, 404, 'IDOR read');
});

await step('security: requests without a token are rejected', async () => {
  const res = await call('GET', '/api/policies');
  expectStatus(res, 401, 'anonymous list');
});

await step('payment: declined card, then UPI success activates policy', async () => {
  const pay = await call('POST', '/api/payments', { token: ctx.token, body: { policy_id: ctx.policy.id } });
  expectStatus(pay, 201, 'start payment');
  expect(pay.data.amount === ctx.policy.premium, 'payment amount differs from policy premium');
  ctx.payment = pay.data;
  const declined = await call('POST', `/api/payments/${pay.data.id}/confirm`, { token: ctx.token, body: { method: 'card', instrument_token: 'tok_visa_fail' } });
  expectStatus(declined, 200, 'declined confirm');
  expect(declined.data.status === 'FAILED', 'expected FAILED');
  const ok = await call('POST', `/api/payments/${pay.data.id}/confirm`, { token: ctx.token, body: { method: 'upi', instrument_token: 'smoke@okbank' } });
  expectStatus(ok, 200, 'confirm');
  expect(ok.data.status === 'SUCCESS' && ok.data.policy_activated, `payment ${ok.data.status}, activated=${ok.data.policy_activated}`);
  const again = await call('POST', `/api/payments/${pay.data.id}/confirm`, { token: ctx.token, body: { method: 'upi', instrument_token: 'smoke@okbank' } });
  expect(again.data.provider_ref === ok.data.provider_ref, 'confirm is not idempotent');
  const policy = await call('GET', `/api/policies/${ctx.policy.id}`, { token: ctx.token });
  expect(policy.data.status === 'ACTIVE', `policy is ${policy.data.status}`);
  ctx.policy = policy.data;
  return ok.data.provider_ref;
});

await step('security: raw card numbers are refused', async () => {
  const offer = ctx.quote.offers[1];
  const p = await call('POST', '/api/policies', { token: ctx.token, body: { quote_id: ctx.quote.id, offer_id: offer.id, insured } });
  const pay = await call('POST', '/api/payments', { token: ctx.token, body: { policy_id: p.data.id } });
  const res = await call('POST', `/api/payments/${pay.data.id}/confirm`, { token: ctx.token, body: { method: 'card', instrument_token: '4111 1111 1111 1111' } });
  expectStatus(res, 422, 'PAN');
  expect(res.data.detail === 'raw_card_data_not_accepted', res.data.detail);
});

await step('claims: file a hospitalisation claim', async () => {
  const today = new Date().toISOString().slice(0, 10);
  const res = await call('POST', '/api/claims', {
    token: ctx.token,
    body: { policy_id: ctx.policy.id, claim_type: 'hospitalisation', incident_date: today, amount: 75000, description: 'Smoke test: admitted for observation' },
  });
  expectStatus(res, 201, 'file claim');
  ctx.claim = res.data;
  const over = await call('POST', '/api/claims', {
    token: ctx.token,
    body: { policy_id: ctx.policy.id, claim_type: 'hospitalisation', incident_date: today, amount: 999999999, description: 'Smoke test: over the limit' },
  });
  expect(over.status === 409 || over.status === 422, `over-limit claim got ${over.status}`);
  return res.data.claim_number;
});

await step('claims: customer cannot approve their own claim', async () => {
  const res = await call('POST', `/api/claims/${ctx.claim.id}/transition`, { token: ctx.token, body: { status: 'UNDER_REVIEW' } });
  expectStatus(res, 403, 'self-approve');
});

await step('claims: admin reviews, approves and settles', async () => {
  const login = await call('POST', '/api/auth/login', { body: ADMIN });
  expectStatus(login, 200, 'admin login');
  const admin = login.data.access_token;
  for (const body of [{ status: 'UNDER_REVIEW' }, { status: 'APPROVED', approved_amount: 70000, note: 'Consumables excluded' }, { status: 'SETTLED' }]) {
    const res = await call('POST', `/api/claims/${ctx.claim.id}/transition`, { token: admin, body });
    expectStatus(res, 200, `transition ${body.status}`);
  }
  const mine = await call('GET', `/api/claims/${ctx.claim.id}`, { token: ctx.token });
  expect(mine.data.status === 'SETTLED' && mine.data.approved_amount === 70000, `claim ${mine.data.status}`);
  return `history: ${mine.data.history.map((h) => h.status).join(' → ')}`;
});

await step('AI advisor: status endpoint reports its mode', async () => {
  const res = await call('GET', '/api/advisor/status');
  expectStatus(res, 200, 'status');
  expect(['ai', 'offline'].includes(res.data.mode), `mode ${res.data.mode}`);
  ctx.aiMode = res.data.mode;
  return res.data.mode === 'ai' ? `ai (${res.data.model})` : 'offline engine (no Anthropic credentials)';
});

await step('AI advisor: recommendation picks are real offers with real prices', async () => {
  const res = await call('POST', '/api/advisor/recommend', {
    token: ctx.token,
    body: { quote_id: ctx.quote.id, needs: 'no room rent limit and a strong claim record' },
  });
  expectStatus(res, 200, 'recommend');
  expect(res.data.picks.length >= 1, 'no picks');
  const offers = Object.fromEntries(ctx.quote.offers.map((o) => [o.id, o]));
  for (const p of res.data.picks) {
    expect(offers[p.offer_id], `pick ${p.offer_id} is not an offer in the quote`);
    expect(p.total_premium === offers[p.offer_id].total_premium, `price mismatch for ${p.plan_name}`);
  }
  return `${res.data.mode}: #1 ${res.data.picks[0].plan_name}`;
});

await step('AI advisor: chat answers from the user\'s own data', async () => {
  const res = await call('POST', '/api/advisor/chat', { token: ctx.token, body: { message: 'Show my policies' } });
  expectStatus(res, 200, 'chat');
  expect(res.data.reply.length > 0, 'empty reply');
  expect(res.data.tools_used.includes('get_my_policies'), `tools used: ${res.data.tools_used}`);
  expect(res.data.reply.includes(ctx.policy.policy_number), 'reply does not mention the policy');
  return `${res.data.mode}, tools: ${res.data.tools_used.join(', ')}`;
});

await step('RAG: knowledge base indexed with hybrid retrieval', async () => {
  const res = await call('GET', '/api/advisor/kb/stats');
  expectStatus(res, 200, 'kb stats');
  expect(res.data.documents >= 12 && res.data.chunks >= 50, `only ${res.data.documents} docs / ${res.data.chunks} chunks`);
  expect(res.data.retrieval === 'hybrid', `retrieval is ${res.data.retrieval} (embedding model not loaded?)`);
  return `${res.data.documents} docs, ${res.data.chunks} chunks, ${res.data.embedder}`;
});

await step('RAG: public search finds the right policy section', async () => {
  const q = encodeURIComponent('When are pre-existing diseases covered on Lotus Complete Care?');
  const res = await call('GET', `/api/advisor/kb/search?q=${q}&category=health`);
  expectStatus(res, 200, 'kb search');
  const top = res.data.results[0];
  expect(top && top.section === 'Waiting periods' && top.heading.includes('Lotus Complete Care'), `top hit: ${top?.heading}`);
  return `${top.heading} (${top.matched_by.join('+')})`;
});

await step('RAG: grounded answer with sources, off-topic refused', async () => {
  const ask = await call('POST', '/api/advisor/ask', { token: ctx.token, body: { question: 'Can I cancel a policy after buying it?' } });
  expectStatus(ask, 200, 'ask');
  expect(ask.data.found && ask.data.sources.length > 0, 'no sources');
  expect(/15/.test(ask.data.answer), `answer lacks the 15-day free look: ${ask.data.answer}`);
  const off = await call('POST', '/api/advisor/ask', { token: ctx.token, body: { question: 'Who won the cricket world cup?' } });
  expect(off.data.found === false && off.data.sources.length === 0, 'off-topic question was answered');
  return `${ask.data.mode}: [1] ${ask.data.sources[0].title} › ${ask.data.sources[0].section}`;
});

await step('security: AI advisor requires login', async () => {
  expectStatus(await call('POST', '/api/advisor/chat', { body: { message: 'hi' } }), 401, 'anonymous chat');
  expectStatus(await call('POST', '/api/advisor/ask', { body: { question: 'free look?' } }), 401, 'anonymous ask');
  expectStatus(await call('GET', '/api/advisor/usage', { token: ctx.token }), 403, 'customer usage report');
});

const failed = results.filter((r) => !r.ok);
mkdirSync(path.join(ROOT, 'reports'), { recursive: true });
writeFileSync(path.join(ROOT, 'reports', 'smoke.json'), JSON.stringify({ base: BASE, ok: failed.length === 0, results }, null, 2));
console.log(
  `\n${failed.length === 0 ? green(`SMOKE PASSED: ${results.length}/${results.length} steps`) : red(`SMOKE FAILED: ${failed.length}/${results.length} steps failed`)}`,
);
process.exit(failed.length === 0 ? 0 : 1);
