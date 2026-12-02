import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import App from '../App.jsx';
import { AuthProvider } from '../auth/AuthContext.jsx';
import CompareTable from '../components/CompareTable.jsx';
import OfferCard from '../components/OfferCard.jsx';
import QuoteForm from '../components/QuoteForm.jsx';


const offer = (id, premium, overrides = {}) => ({
  id,
  plan_id: `p-${id}`,
  plan_name: `Plan ${id}`,
  insurer: { id: 'i1', name: 'Aegis Shield General', rating: 4.5, claim_settlement_ratio: 98.2, brand_color: '#123456' },
  cover_amount: 1000000,
  base_premium: premium / 1.18,
  gst: premium - premium / 1.18,
  total_premium: premium,
  coverage_days: 365,
  breakdown: [{ label: 'Age factor', value: 'x1.35' }],
  features: ['No room rent limit', 'Restore benefit'],
  network_hospitals: 9800,
  ...overrides,
});

function renderApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('QuoteForm', () => {
  it('submits a typed payload', async () => {
    const onSubmit = vi.fn();
    render(<QuoteForm category="health" onSubmit={onSubmit} busy={false} />);
    const ages = screen.getByLabelText(/Ages of people/);
    await userEvent.clear(ages);
    await userEvent.type(ages, '45, 40');
    await userEvent.click(screen.getByLabelText(/tobacco/));
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        category: 'health',
        details: expect.objectContaining({ member_ages: [45, 40], smoker: true }),
      }),
    );
  });

  it('shows a validation message instead of submitting bad ages', async () => {
    const onSubmit = vi.fn();
    render(<QuoteForm category="travel" onSubmit={onSubmit} busy={false} />);
    const ages = screen.getByLabelText(/Traveller ages/);
    await userEvent.clear(ages);
    await userEvent.type(ages, 'thirty');
    await userEvent.click(screen.getByRole('button', { name: /view plans/i }));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(/whole numbers/);
  });
});

describe('OfferCard', () => {
  it('renders price, features, breakdown and actions', async () => {
    const onBuy = vi.fn();
    const onToggle = vi.fn();
    render(
      <OfferCard offer={offer('a', 11800)} category="health" compared={false} onToggleCompare={onToggle} onBuy={onBuy} isBest />,
    );
    expect(screen.getByText('₹11,800')).toBeInTheDocument();
    expect(screen.getByText('Lowest premium')).toBeInTheDocument();
    expect(screen.getByText('No room rent limit')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /show premium breakdown/i }));
    expect(screen.getByText('Age factor')).toBeInTheDocument();
    expect(screen.getByText('GST @ 18%')).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText(/compare plan a/i));
    expect(onToggle).toHaveBeenCalledWith('a');
    await userEvent.click(screen.getByRole('button', { name: /buy now/i }));
    expect(onBuy).toHaveBeenCalled();
  });
});

describe('CompareTable', () => {
  it('needs two offers and marks feature coverage', () => {
    const { container, rerender } = render(<CompareTable offers={[offer('a', 100)]} onRemove={vi.fn()} onBuy={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    rerender(
      <CompareTable
        offers={[offer('a', 100), offer('b', 200, { features: ['Restore benefit'] })]}
        onRemove={vi.fn()}
        onBuy={vi.fn()}
      />,
    );
    expect(screen.getByRole('region', { name: /plan comparison/i })).toBeInTheDocument();
    expect(screen.getAllByLabelText('Not included')).toHaveLength(1);
  });
});

describe('routing and auth', () => {
  it('redirects anonymous users from the dashboard to login with next', async () => {
    renderApp('/dashboard');
    expect(await screen.findByRole('heading', { name: /log in/i })).toBeInTheDocument();
  });

  it('logs in and lands on the requested page', async () => {
    const fetchMock = vi.fn(async (url) => {
      if (url === '/api/auth/login') {
        return {
          ok: true,
          status: 200,
          text: async () =>
            JSON.stringify({
              access_token: `h.${btoa(JSON.stringify({ exp: 4102444800 }))}.s`,
              user: { full_name: 'Asha Rao', email: 'asha@example.com', role: 'customer' },
            }),
        };
      }
      return { ok: true, status: 200, text: async () => '[]' };
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/login?next=%2Fdashboard']}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>,
    );
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'Str0ng!Pass');
    await userEvent.click(screen.getByRole('button', { name: /^log in$/i }));
    expect(await screen.findByRole('heading', { name: /welcome, asha rao/i })).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/policies', expect.anything()));
    const policiesCall = fetchMock.mock.calls.find(([u]) => u === '/api/policies');
    expect(policiesCall[1].headers.Authorization).toMatch(/^Bearer h\./);
  });

  it('shows a friendly error on bad credentials', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: false, status: 401, text: async () => '{"detail":"invalid_credentials"}' })),
    );
    renderApp('/login');
    await userEvent.type(screen.getByLabelText('Email'), 'x@example.com');
    await userEvent.type(screen.getByLabelText('Password'), 'nope');
    await userEvent.click(screen.getByRole('button', { name: /^log in$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/incorrect/);
  });

  it('sends unknown quote categories home and unknown pages to 404', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, text: async () => '[]' })));
    renderApp('/quote/pets');
    expect(await screen.findByRole('heading', { name: /compare insurance/i })).toBeInTheDocument();
    renderApp('/definitely-not-here');
    expect(await screen.findByRole('heading', { name: /page not found/i })).toBeInTheDocument();
  });

  it('keeps customers out of the admin claims desk', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, text: async () => '[]' })));
    const token = `h.${btoa(JSON.stringify({ exp: 4102444800 }))}.s`;
    sessionStorage.setItem(
      'insurehub.session',
      JSON.stringify({ token, user: { full_name: 'Asha Rao', role: 'customer' } }),
    );
    render(
      <MemoryRouter initialEntries={['/admin/claims']}>
        <AuthProvider>
          <Routes>
            <Route path="/*" element={<App />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: /welcome, asha rao/i })).toBeInTheDocument();
  });
});
