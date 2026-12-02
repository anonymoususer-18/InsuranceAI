// Tests for the AI features: Hub chat widget, AI recommendation panel, quote deep links.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import App from '../App.jsx';
import { AuthProvider } from '../auth/AuthContext.jsx';

const TOKEN = `h.${btoa(JSON.stringify({ exp: 4102444800 }))}.s`;

function login() {
  sessionStorage.setItem(
    'insurehub.session',
    JSON.stringify({ token: TOKEN, user: { full_name: 'Asha Rao', email: 'asha@example.com', role: 'customer' } }),
  );
}

function fakeBackend(routes) {
  const calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, init = {}) => {
      const method = init.method ?? 'GET';
      const body = init.body ? JSON.parse(init.body) : undefined;
      calls.push({ method, url, body, headers: init.headers });
      const key = Object.keys(routes).find((k) => {
        const [m, pattern] = k.split(' ');
        return m === method && new RegExp(`^${pattern}$`).test(url);
      });
      if (!key) return { ok: true, status: 200, text: async () => '[]' };
      let result = typeof routes[key] === 'function' ? routes[key](body) : routes[key];
      let status = 200;
      if (Array.isArray(result) && typeof result[0] === 'number') [status, result] = result;
      return { ok: status < 400, status, text: async () => JSON.stringify(result) };
    }),
  );
  return calls;
}

const renderAt = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );

const ins = (name, rating = 4.5, csr = 98) => ({ id: name, name, rating, claim_settlement_ratio: csr, brand_color: '#123' });
const offer = (id, premium, insurer) => ({
  id, plan_id: `p-${id}`, plan_name: `Plan ${id.toUpperCase()}`, insurer, cover_amount: 1000000,
  base_premium: premium, gst: 0, total_premium: premium, coverage_days: 365, breakdown: [],
  features: ['Feature'], network_hospitals: null,
});
const QUOTE = {
  id: 'q-ai', category: 'health', expired: false, details: {},
  offers: [offer('a', 9000, ins('Budget Co', 4.0, 95)), offer('b', 11000, ins('Aegis', 4.6, 98.5))],
  ineligible: [],
};

describe('Hub chat widget', () => {
  it('asks anonymous users to log in', async () => {
    fakeBackend({ 'GET /api/advisor/status': { mode: 'offline', model: null } });
    renderAt('/');
    await userEvent.click(screen.getByRole('button', { name: /ask hub/i }));
    const panel = screen.getByRole('region', { name: /hub insurance assistant/i });
    expect(within(panel).getByText(/log in to chat/i)).toBeInTheDocument();
  });

  it('chats with history, shows AI mode and quote cards linking to the comparison', async () => {
    login();
    const calls = fakeBackend({
      'GET /api/advisor/status': { mode: 'ai', model: 'claude-opus-5-5' },
      'POST /api/advisor/chat': (body) =>
        body.history.length === 0
          ? { reply: 'Sure — how old are you both?', mode: 'ai', quotes: [], tools_used: [] }
          : {
              reply: 'Plan A is cheapest at ₹9,000.\nPlan B has a better claim record.',
              mode: 'ai',
              quotes: [{ quote_id: 'q-ai', category: 'health', offer_count: 2, best_premium: 9000, best_plan: 'Plan A' }],
              tools_used: ['quote_health'],
            },
    });
    renderAt('/');
    await userEvent.click(screen.getByRole('button', { name: /ask hub/i }));
    expect(await screen.findByText('AI · Claude')).toBeInTheDocument();

    const box = screen.getByLabelText('Message Hub');
    await userEvent.type(box, 'Health cover for my wife and me{Enter}');
    expect(await screen.findByText('Sure — how old are you both?')).toBeInTheDocument();

    await userEvent.type(box, '34 and 31');
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(await screen.findByText(/Plan A is cheapest/)).toBeInTheDocument();

    const second = calls.filter((c) => c.url === '/api/advisor/chat')[1];
    expect(second.body.history).toEqual([
      { role: 'user', content: 'Health cover for my wife and me' },
      { role: 'assistant', content: 'Sure — how old are you both?' },
    ]);
    expect(second.headers.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(screen.getByRole('link', { name: 'View plans' })).toHaveAttribute('href', '/quote/health?quote=q-ai');
  });

  it('starts from a suggestion chip and renders model text as plain text', async () => {
    login();
    fakeBackend({
      'GET /api/advisor/status': { mode: 'offline', model: null },
      'POST /api/advisor/chat': { reply: '<img src=x onerror=alert(1)> Zero dep explained', mode: 'offline', quotes: [], tools_used: [] },
    });
    const { container } = renderAt('/');
    await userEvent.click(screen.getByRole('button', { name: /ask hub/i }));
    await userEvent.click(screen.getByRole('button', { name: /zero depreciation/i }));
    expect(await screen.findByText(/Zero dep explained/)).toBeInTheDocument();
    expect(container.querySelector('.chat-log img')).toBeNull();
    expect(screen.getByText('Basic mode')).toBeInTheDocument();
  });

  it('shows a friendly error when the assistant is unreachable', async () => {
    login();
    fakeBackend({
      'GET /api/advisor/status': { mode: 'ai', model: 'x' },
      'POST /api/advisor/chat': [429, { detail: 'rate_limited' }],
    });
    renderAt('/');
    await userEvent.click(screen.getByRole('button', { name: /ask hub/i }));
    await userEvent.type(screen.getByLabelText('Message Hub'), 'hello{Enter}');
    expect(await screen.findByText(/Too many attempts/)).toBeInTheDocument();
  });
});

describe('AI recommendation panel', () => {
  it('opens a shared quote from a link and recommends plans with reasons', async () => {
    login();
    const calls = fakeBackend({
      'GET /api/quotes/q-ai': QUOTE,
      'POST /api/advisor/recommend': {
        quote_id: 'q-ai',
        mode: 'ai',
        summary: 'Plan B suits a young couple best.',
        picks: [
          { offer_id: 'b', rank: 1, headline: 'Best overall', plan_name: 'Plan B', insurer_name: 'Aegis', total_premium: 11000, why: ['98.5% claims settled'], watch_out: ['₹2,000 more than the cheapest'] },
        ],
        questions_to_consider: ['Planning a child soon?'],
      },
    });
    renderAt('/quote/health?quote=q-ai');
    expect(await screen.findByText('2 plans found')).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/what matters most/i), 'maternity cover');
    await userEvent.click(screen.getByRole('button', { name: /recommend the best plans/i }));
    expect(await screen.findByText('Plan B suits a young couple best.')).toBeInTheDocument();
    expect(screen.getByText('98.5% claims settled')).toBeInTheDocument();
    expect(screen.getByText('₹2,000 more than the cheapest')).toBeInTheDocument();
    expect(screen.getByText('Planning a child soon?')).toBeInTheDocument();
    const rec = calls.find((c) => c.url === '/api/advisor/recommend');
    expect(rec.body).toEqual({ quote_id: 'q-ai', needs: 'maternity cover' });

    await userEvent.click(screen.getByRole('button', { name: 'Buy Plan B' }));
    expect(await screen.findByRole('heading', { name: /checkout/i })).toBeInTheDocument();
  });

  it('labels the rule-based fallback and asks anonymous users to log in', async () => {
    fakeBackend({ 'POST /api/quotes': [201, QUOTE] });
    renderAt('/quote/health');
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    expect(await screen.findByText(/to get a personalised AI recommendation/)).toBeInTheDocument();
  });

  it('shows the offline badge when AI is not configured', async () => {
    login();
    fakeBackend({
      'GET /api/quotes/q-ai': QUOTE,
      'POST /api/advisor/recommend': {
        quote_id: 'q-ai', mode: 'offline', summary: 'Plan A is the best balance.', fallback_reason: 'not_configured',
        picks: [{ offer_id: 'a', rank: 1, headline: 'Best overall match', plan_name: 'Plan A', insurer_name: 'Budget Co', total_premium: 9000, why: ['Lowest premium'], watch_out: [] }],
        questions_to_consider: [],
      },
    });
    renderAt('/quote/health?quote=q-ai');
    await userEvent.click(await screen.findByRole('button', { name: /recommend the best plans/i }));
    expect(await screen.findByText('Rule-based (AI offline)')).toBeInTheDocument();
  });

  it('reports a missing shared quote', async () => {
    login();
    fakeBackend({ 'GET /api/quotes/missing': [404, { detail: 'quote_not_found' }] });
    renderAt('/quote/health?quote=missing');
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/could not be found/));
  });
});
