// Page-level tests against a fake backend: exercises real components, routing and the api client.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import App from '../App.jsx';
import { AuthProvider } from '../auth/AuthContext.jsx';

const TOKEN = `h.${btoa(JSON.stringify({ exp: 4102444800 }))}.s`;

function login(role = 'customer') {
  sessionStorage.setItem(
    'insurehub.session',
    JSON.stringify({
      token: TOKEN,
      user: { full_name: 'Asha Rao', email: 'asha@example.com', phone: '9876543210', role },
    }),
  );
}

/** routes: { 'GET /api/x': handler(body, url) | value } ; handler returns value or [status, value] */
function fakeBackend(routes) {
  const calls = [];
  const fetchMock = vi.fn(async (url, init = {}) => {
    const method = init.method ?? 'GET';
    const body = init.body ? JSON.parse(init.body) : undefined;
    calls.push({ method, url, body });
    const key = Object.keys(routes).find((k) => {
      const [m, pattern] = k.split(' ');
      return m === method && new RegExp(`^${pattern}$`).test(url);
    });
    if (!key) return { ok: false, status: 404, text: async () => '{"detail":"not_found"}' };
    const handler = routes[key];
    let result = typeof handler === 'function' ? handler(body, url) : handler;
    let status = 200;
    if (Array.isArray(result) && typeof result[0] === 'number') [status, result] = result;
    return { ok: status < 400, status, text: async () => JSON.stringify(result) };
  });
  vi.stubGlobal('fetch', fetchMock);
  return calls;
}

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const insurer = (name, rating, csr) => ({ id: name, name, rating, claim_settlement_ratio: csr, brand_color: '#123' });
const offer = (id, premium, ins) => ({
  id,
  plan_id: `p-${id}`,
  plan_name: `Plan ${id.toUpperCase()}`,
  insurer: ins,
  cover_amount: 1000000,
  base_premium: premium - 100,
  gst: 100,
  total_premium: premium,
  coverage_days: 365,
  breakdown: [],
  features: [`Feature ${id}`],
  network_hospitals: null,
});
const QUOTE = {
  id: 'q1',
  category: 'health',
  expired: false,
  offers: [offer('a', 9000, insurer('Low Rated', 3.9, 99.5)), offer('b', 12000, insurer('High Rated', 4.8, 95))],
  ineligible: [{ plan_id: 'x', plan_name: 'Senior Plan', insurer_name: 'Harbor', reason: 'eldest member must be at least 55' }],
};
const POLICY = {
  id: 'pol1',
  policy_number: 'IH-HLT-2026-AAAA1111',
  status: 'PENDING_PAYMENT',
  category: 'health',
  plan_name: 'Plan A',
  insurer_name: 'Low Rated',
  cover_amount: 1000000,
  premium: 9000,
  coverage_days: 365,
  insured_name: 'Asha Rao',
  end_date: null,
  within_free_look: false,
};

describe('Home', () => {
  it('renders categories and insurers from the catalog', async () => {
    fakeBackend({
      'GET /api/catalog/categories': [{ key: 'health', title: 'Health Insurance', tagline: 't', plan_count: 4 }],
      'GET /api/catalog/insurers': [{ id: 'i', name: 'Aegis Shield General', brand_color: '#000', claim_settlement_ratio: 98.2 }],
    });
    renderAt('/');
    expect(await screen.findByText('4 plans')).toBeInTheDocument();
    expect(await screen.findByText('Aegis Shield General')).toBeInTheDocument();
  });
});

describe('QuotePage', () => {
  it('shows sorted offers, ineligible reasons, sorting and comparison', async () => {
    const calls = fakeBackend({ 'POST /api/quotes': [201, QUOTE] });
    renderAt('/quote/health');
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    expect(await screen.findByText('2 plans found')).toBeInTheDocument();
    expect(calls[0].body.category).toBe('health');

    let cards = screen.getAllByRole('article');
    expect(within(cards[0]).getByText('Plan A')).toBeInTheDocument();
    expect(within(cards[0]).getByText('Lowest premium')).toBeInTheDocument();
    expect(screen.getByText(/eldest member must be at least 55/)).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText('Sort plans'), 'rating');
    cards = screen.getAllByRole('article');
    expect(within(cards[0]).getByText('Plan B')).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText('Compare Plan A'));
    expect(screen.getByText(/pick at least 2/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText('Compare Plan B'));
    expect(screen.getByRole('region', { name: /plan comparison/i })).toBeInTheDocument();
  });

  it('sends anonymous buyers to login and keeps the checkout target', async () => {
    fakeBackend({ 'POST /api/quotes': [201, QUOTE] });
    renderAt('/quote/health');
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    await userEvent.click((await screen.findAllByRole('button', { name: /buy now/i }))[0]);
    expect(await screen.findByRole('heading', { name: /log in/i })).toBeInTheDocument();
  });

  it('shows backend errors', async () => {
    fakeBackend({ 'POST /api/quotes': [502, { detail: 'upstream_unavailable' }] });
    renderAt('/quote/life');
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/temporarily unavailable/);
  });
});

describe('Checkout', () => {
  it('creates a policy, survives a declined payment and activates on success', async () => {
    login();
    let attempts = 0;
    const calls = fakeBackend({
      'GET /api/quotes/q1': QUOTE,
      'POST /api/policies': [201, POLICY],
      'POST /api/payments': [201, { id: 'pay1', amount: 9000, status: 'CREATED', attempts: 0 }],
      'POST /api/payments/pay1/confirm': (body) => {
        attempts += 1;
        return body.instrument_token.includes('fail')
          ? { id: 'pay1', amount: 9000, status: 'FAILED', attempts, failure_reason: 'declined_by_issuer' }
          : { id: 'pay1', amount: 9000, status: 'SUCCESS', attempts, provider_ref: 'TXN123', policy_activated: true };
      },
      'GET /api/policies/pol1': { ...POLICY, status: 'ACTIVE', start_date: '2026-12-01T00:00:00Z', end_date: '2027-12-01T00:00:00Z' },
    });
    renderAt('/checkout?quote=q1&offer=a');

    expect(await screen.findByText('Plan A')).toBeInTheDocument();
    expect(screen.getByLabelText(/Full name/)).toHaveValue('Asha Rao');
    await userEvent.type(screen.getByLabelText('Date of birth'), '1992-04-10');
    await userEvent.click(screen.getByRole('button', { name: /continue to pay/i }));

    expect(await screen.findByRole('heading', { name: /pay ₹9,000/i })).toBeInTheDocument();
    const buy = calls.find((c) => c.url === '/api/policies');
    expect(buy.body).toMatchObject({ quote_id: 'q1', offer_id: 'a' });
    expect(buy.body.insured).not.toHaveProperty('nominee_name');
    expect(buy.body).not.toHaveProperty('premium');

    await userEvent.click(screen.getByLabelText('Saved card'));
    await userEvent.selectOptions(screen.getByLabelText('Pay using'), 'tok_visa_fail');
    await userEvent.click(screen.getByRole('button', { name: /^pay ₹9,000$/i }));
    expect(await screen.findByText(/was declined/)).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText('UPI'));
    await userEvent.click(screen.getByRole('button', { name: /^pay ₹9,000$/i }));
    expect(await screen.findByText(/you're covered/i)).toBeInTheDocument();
    expect(screen.getByText('active')).toBeInTheDocument();
    expect(screen.getByText(/TXN123/)).toBeInTheDocument();
  });

  it('resumes payment for an existing pending policy', async () => {
    login();
    fakeBackend({
      'GET /api/policies/pol1': POLICY,
      'POST /api/payments': { id: 'pay1', amount: 9000, status: 'CREATED', attempts: 0 },
    });
    renderAt('/checkout?policy=pol1');
    expect(await screen.findByRole('heading', { name: /pay ₹9,000/i })).toBeInTheDocument();
  });

  it('handles a missing offer', async () => {
    login();
    fakeBackend({ 'GET /api/quotes/q1': QUOTE });
    renderAt('/checkout?quote=q1&offer=zzz');
    expect(await screen.findByText(/no longer part of this quote/)).toBeInTheDocument();
  });
});

describe('Dashboard', () => {
  it('lists policies, claims and payments with actions', async () => {
    login();
    const active = { ...POLICY, id: 'pol2', status: 'ACTIVE', within_free_look: true, policy_number: 'IH-2' };
    const calls = fakeBackend({
      'GET /api/policies': [POLICY, active],
      'GET /api/claims': [
        {
          id: 'c1', claim_number: 'CLM-1', policy_number: 'IH-2', claim_type: 'hospitalisation',
          amount_claimed: 5000, approved_amount: null, status: 'SUBMITTED', created_at: '2026-12-01T00:00:00Z',
        },
      ],
      'GET /api/payments': [
        { id: 'p1', created_at: '2026-12-01T00:00:00Z', policy_number: 'IH-2', amount: 9000, method: 'upi', instrument_masked: 'de***@okbank', provider_ref: 'TXN1', status: 'SUCCESS' },
      ],
      'POST /api/policies/pol2/cancel': { ...active, status: 'CANCELLED' },
      'POST /api/claims/c1/withdraw': {},
    });
    renderAt('/dashboard');

    expect(await screen.findByRole('link', { name: 'Pay now' })).toHaveAttribute('href', '/checkout?policy=pol1');
    expect(screen.getByRole('link', { name: 'File a claim' })).toHaveAttribute('href', '/claims/new?policy=pol2');
    await userEvent.click(screen.getByRole('button', { name: /cancel \(free look\)/i }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/policies/pol2/cancel')).toBe(true));

    await userEvent.click(screen.getByRole('tab', { name: /claims/i }));
    expect(screen.getByText('CLM-1')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Withdraw' }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/claims/c1/withdraw')).toBe(true));

    await userEvent.click(screen.getByRole('tab', { name: /payments/i }));
    expect(screen.getByText('TXN1')).toBeInTheDocument();
  });

  it('shows an empty state', async () => {
    login();
    fakeBackend({ 'GET /api/policies': [], 'GET /api/claims': [], 'GET /api/payments': [] });
    renderAt('/dashboard');
    expect(await screen.findByText(/no policies yet/i)).toBeInTheDocument();
  });
});

describe('FileClaim', () => {
  const routes = {
    'GET /api/policies/pol2': { ...POLICY, id: 'pol2', status: 'ACTIVE' },
    'GET /api/claims/types': [{ category: 'health', claim_types: ['day_care', 'hospitalisation'] }],
  };

  it('files a claim with the right payload', async () => {
    login();
    const calls = fakeBackend({
      ...routes,
      'POST /api/claims': [201, { id: 'c1' }],
      'GET /api/policies': [],
      'GET /api/claims': [],
      'GET /api/payments': [],
    });
    renderAt('/claims/new?policy=pol2');
    await userEvent.selectOptions(await screen.findByLabelText('Claim type'), 'hospitalisation');
    await userEvent.type(screen.getByLabelText(/Amount claimed/), '25000');
    await userEvent.type(screen.getByLabelText(/What happened/), 'Hospitalised for three days');
    await userEvent.click(screen.getByRole('button', { name: /submit claim/i }));
    expect(await screen.findByRole('heading', { name: /welcome/i })).toBeInTheDocument();
    const filed = calls.find((c) => c.method === 'POST' && c.url === '/api/claims');
    expect(filed.body).toMatchObject({ policy_id: 'pol2', claim_type: 'hospitalisation', amount: 25000 });
  });

  it('shows rule violations from the claims service', async () => {
    login();
    fakeBackend({ ...routes, 'POST /api/claims': [409, { detail: 'exceeds_remaining_cover' }] });
    renderAt('/claims/new?policy=pol2');
    await userEvent.type(await screen.findByLabelText(/Amount claimed/), '99999999');
    await userEvent.type(screen.getByLabelText(/What happened/), 'Very large claim amount');
    await userEvent.click(screen.getByRole('button', { name: /submit claim/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/exceeds the cover remaining/);
  });

  it('asks for a policy when none is given', () => {
    login();
    fakeBackend({});
    renderAt('/claims/new');
    expect(screen.getByText(/choose an active policy/i)).toBeInTheDocument();
  });
});

describe('Register', () => {
  it('creates an account and lands on the dashboard', async () => {
    const calls = fakeBackend({
      'POST /api/auth/register': [201, { access_token: TOKEN, user: { full_name: 'Ravi Kumar', role: 'customer' } }],
      'GET /api/policies': [],
      'GET /api/claims': [],
      'GET /api/payments': [],
    });
    renderAt('/register');
    await userEvent.type(screen.getByLabelText('Full name'), 'Ravi Kumar');
    await userEvent.type(screen.getByLabelText('Email'), 'ravi@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Str0ng!Pass');
    await userEvent.click(screen.getByRole('button', { name: /sign up/i }));
    expect(await screen.findByRole('heading', { name: /welcome, ravi kumar/i })).toBeInTheDocument();
    expect(calls[0].body).toEqual({ full_name: 'Ravi Kumar', email: 'ravi@example.com', phone: null, password: 'Str0ng!Pass' });
  });

  it('explains a duplicate email', async () => {
    fakeBackend({ 'POST /api/auth/register': [409, { detail: 'email_already_registered' }] });
    renderAt('/register');
    await userEvent.type(screen.getByLabelText('Full name'), 'Ravi Kumar');
    await userEvent.type(screen.getByLabelText('Email'), 'ravi@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Str0ng!Pass');
    await userEvent.click(screen.getByRole('button', { name: /sign up/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/already exists/);
  });
});

describe('AdminClaims', () => {
  it('lets an admin move a claim through review', async () => {
    login('admin');
    const claim = {
      id: 'c1', claim_number: 'CLM-9', claim_type: 'hospitalisation', policy_number: 'IH-2',
      incident_date: '2026-11-20', created_at: '2026-11-21T00:00:00Z', description: 'Dengue',
      amount_claimed: 50000, approved_amount: null, status: 'UNDER_REVIEW',
    };
    const calls = fakeBackend({
      'GET /api/claims\\?all_users=true.*': [claim],
      'POST /api/claims/c1/transition': (body) => ({ ...claim, status: body.status }),
    });
    renderAt('/admin/claims');
    expect(await screen.findByText(/CLM-9/)).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText('Approved amount'));
    await userEvent.type(screen.getByLabelText('Approved amount'), '40000');
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }));
    await waitFor(() => {
      const t = calls.find((c) => c.method === 'POST');
      expect(t.body).toEqual({ status: 'APPROVED', approved_amount: 40000 });
    });
    await userEvent.selectOptions(screen.getByLabelText('Filter by status'), 'SETTLED');
    await waitFor(() => expect(calls.some((c) => c.url.includes('status=SETTLED'))).toBe(true));
  });
});
