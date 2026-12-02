// RAG UI: Help Centre (grounded answers + passage search) and cited sources in chat.
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import App from '../App.jsx';
import { AuthProvider } from '../auth/AuthContext.jsx';

const TOKEN = `h.${btoa(JSON.stringify({ exp: 4102444800 }))}.s`;
const login = () =>
  sessionStorage.setItem(
    'insurehub.session',
    JSON.stringify({ token: TOKEN, user: { full_name: 'Asha Rao', email: 'asha@example.com', role: 'customer' } }),
  );

function fakeBackend(routes) {
  const calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, init = {}) => {
      const method = init.method ?? 'GET';
      const body = init.body ? JSON.parse(init.body) : undefined;
      calls.push({ method, url, body });
      const key = Object.keys(routes).find((k) => {
        const [m, pattern] = k.split(' ');
        return m === method && new RegExp(`^${pattern}$`).test(url);
      });
      const result = key ? (typeof routes[key] === 'function' ? routes[key](body, url) : routes[key]) : [];
      return { ok: true, status: 200, text: async () => JSON.stringify(result) };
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

const SOURCE = {
  n: 1,
  doc_id: 'health-plan-wordings',
  title: 'Health plan wordings',
  section: 'Waiting periods',
  heading: 'Health plan wordings > Lotus Complete Care > Waiting periods',
  snippet: 'Pre-existing diseases: 36 months.',
};
const STATS = { documents: 12, chunks: 102, retrieval: 'hybrid', embedder: 'BAAI/bge-small-en-v1.5', titles: [] };
const SEARCH = {
  query: 'q',
  retrieval: 'hybrid',
  results: [{ ...SOURCE, score: 0.03, matched_by: ['bm25', 'dense'], category: 'health' }],
};

describe('Help centre', () => {
  it('shows passages publicly and asks anonymous users to log in for an answer', async () => {
    const calls = fakeBackend({
      'GET /api/advisor/kb/stats': STATS,
      'GET /api/advisor/kb/search.*': SEARCH,
    });
    renderAt('/help');
    expect(await screen.findByText(/12 documents · 102 passages · hybrid keyword \+ semantic search/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Your question'), 'lotus waiting period');
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }));

    const passages = await screen.findByRole('region', { name: /matching passages/i });
    expect(within(passages).getByText('Health plan wordings › Waiting periods')).toBeInTheDocument();
    expect(within(passages).getByText('matched by bm25 + dense')).toBeInTheDocument();
    const loginLinks = screen.getAllByRole('link', { name: 'Log in' }).map((a) => a.getAttribute('href'));
    expect(loginLinks).toContain('/login?next=%2Fhelp'); // in-page prompt (the header has its own)
    expect(calls.some((c) => c.url.startsWith('/api/advisor/ask'))).toBe(false);
    expect(calls.find((c) => c.url.startsWith('/api/advisor/kb/search')).url).toContain('q=lotus+waiting+period');
  });

  it('gives logged-in users a cited answer, filtered by topic', async () => {
    login();
    const calls = fakeBackend({
      'GET /api/advisor/kb/stats': STATS,
      'GET /api/advisor/kb/search.*': SEARCH,
      'POST /api/advisor/ask': {
        answer: 'On Lotus Complete Care, pre-existing diseases are covered after 36 months. [1]',
        mode: 'ai',
        found: true,
        sources: [SOURCE],
      },
    });
    renderAt('/help');
    await userEvent.selectOptions(screen.getByLabelText('Topic'), 'health');
    await userEvent.click(screen.getByRole('button', { name: /pre-existing diseases covered on Lotus/i }));

    const answer = await screen.findByRole('region', { name: 'Answer' });
    expect(within(answer).getByText(/covered after 36 months. \[1\]/)).toBeInTheDocument();
    expect(within(answer).getByText('AI · Claude, from our documents')).toBeInTheDocument();
    expect(within(answer).getByText(/Health plan wordings › Waiting periods/)).toBeInTheDocument();
    const ask = calls.find((c) => c.url === '/api/advisor/ask');
    expect(ask.body).toEqual({ question: 'When are pre-existing diseases covered on Lotus Complete Care?', category: 'health' });
  });

  it('labels offline answers and handles no matches', async () => {
    login();
    fakeBackend({
      'GET /api/advisor/kb/stats': { ...STATS, retrieval: 'lexical' },
      'GET /api/advisor/kb/search.*': { query: 'q', retrieval: 'lexical', results: [] },
      'POST /api/advisor/ask': { answer: "I couldn't find that in InsureHub's documents.", mode: 'offline', found: false, sources: [] },
    });
    renderAt('/help');
    expect(await screen.findByText(/keyword search/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Your question'), 'cricket scores');
    await userEvent.click(screen.getByRole('button', { name: 'Ask' }));
    expect(await screen.findByText('Quoted from our documents')).toBeInTheDocument();
    expect(screen.getByText(/Nothing in our documents matches that/)).toBeInTheDocument();
  });
});

describe('chat sources', () => {
  it('lists cited knowledge-base passages under the reply', async () => {
    login();
    fakeBackend({
      'GET /api/advisor/status': { mode: 'ai', model: 'claude-opus-5-5' },
      'POST /api/advisor/chat': {
        reply: 'Pre-existing diseases are covered after 36 months. [1]',
        mode: 'ai',
        quotes: [],
        tools_used: ['search_knowledge_base'],
        sources: [SOURCE],
      },
    });
    renderAt('/');
    await userEvent.click(screen.getByRole('button', { name: /ask hub/i }));
    await userEvent.type(screen.getByLabelText('Message Hub'), 'Lotus waiting period?{Enter}');
    expect(await screen.findByText(/covered after 36 months. \[1\]/)).toBeInTheDocument();
    await userEvent.click(screen.getByText(/Health plan wordings › Waiting periods/));
    expect(screen.getByText('Pre-existing diseases: 36 months.')).toBeVisible();
  });
});
