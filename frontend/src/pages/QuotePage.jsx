import { useEffect, useMemo, useState } from 'react';
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import AiRecommendation from '../components/AiRecommendation.jsx';
import CompareTable from '../components/CompareTable.jsx';
import OfferCard from '../components/OfferCard.jsx';
import QuoteForm from '../components/QuoteForm.jsx';
import { Alert } from '../components/ui.jsx';
import { SORTERS } from '../quote/payload.js';

const TITLES = {
  health: 'Health insurance',
  life: 'Term life insurance',
  motor: 'Car insurance',
  travel: 'Travel insurance',
};
const MAX_COMPARE = 3;

export default function QuotePage() {
  const { category } = useParams();
  const navigate = useNavigate();
  const { isAuthenticated } = useAuth();
  const [quote, setQuote] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sortKey, setSortKey] = useState('premium');
  const [compare, setCompare] = useState([]);
  const [params] = useSearchParams();
  const sharedQuoteId = params.get('quote');

  // Open a quote created elsewhere (e.g. by the Hub assistant) via ?quote=<id>;
  // otherwise start fresh whenever the category changes.
  useEffect(() => {
    let active = true;
    setCompare([]);
    setError(null);
    if (!sharedQuoteId) {
      setQuote(null);
      return undefined;
    }
    endpoints
      .getQuote(sharedQuoteId)
      .then((q) => active && setQuote(q))
      .catch((err) => active && setError(err));
    return () => {
      active = false;
    };
  }, [category, sharedQuoteId]);

  const offers = useMemo(
    () => (quote ? [...quote.offers].sort(SORTERS[sortKey]) : []),
    [quote, sortKey],
  );
  const cheapestId = quote?.offers.length
    ? quote.offers.reduce((a, b) => (a.total_premium <= b.total_premium ? a : b)).id
    : null;

  if (!TITLES[category]) return <Navigate to="/" replace />;

  const getQuote = async (payload) => {
    setBusy(true);
    setError(null);
    setCompare([]);
    try {
      setQuote(await endpoints.createQuote(payload));
    } catch (err) {
      setError(err);
      setQuote(null);
    } finally {
      setBusy(false);
    }
  };

  const toggleCompare = (id) =>
    setCompare((ids) => {
      if (ids.includes(id)) return ids.filter((x) => x !== id);
      return ids.length >= MAX_COMPARE ? ids : [...ids, id];
    });

  const buy = (offer) => {
    const target = `/checkout?quote=${encodeURIComponent(quote.id)}&offer=${encodeURIComponent(offer.id)}`;
    void navigate(isAuthenticated ? target : `/login?next=${encodeURIComponent(target)}`);
  };

  return (
    <div className="quote-page">
      <h1>{TITLES[category]}</h1>
      <p className="lead muted">Tell us a little about what you need — we&apos;ll price every plan instantly.</p>
      <QuoteForm key={category} category={category} onSubmit={getQuote} busy={busy} />
      <Alert error={error} />

      {quote && (
        <section className="results" aria-live="polite">
          <div className="results-bar">
            <h2>
              {offers.length} plan{offers.length === 1 ? '' : 's'} found
            </h2>
            <label>
              Sort by{' '}
              <select value={sortKey} onChange={(e) => setSortKey(e.target.value)} aria-label="Sort plans">
                <option value="premium">Lowest premium</option>
                <option value="claims">Claim settlement ratio</option>
                <option value="rating">Insurer rating</option>
              </select>
            </label>
          </div>

          <AiRecommendation key={quote.id} quote={quote} onBuy={buy} />

          {compare.length > 0 && (
            <p className="muted">
              {compare.length}/{MAX_COMPARE} selected for comparison
              {compare.length < 2 ? ' — pick at least 2' : ''}
            </p>
          )}
          <CompareTable
            offers={quote.offers.filter((o) => compare.includes(o.id))}
            onRemove={toggleCompare}
            onBuy={buy}
          />

          {offers.map((offer) => (
            <OfferCard
              key={offer.id}
              offer={offer}
              category={category}
              isBest={offer.id === cheapestId}
              compared={compare.includes(offer.id)}
              onToggleCompare={toggleCompare}
              onBuy={buy}
            />
          ))}

          {quote.ineligible.length > 0 && (
            <details className="card ineligible">
              <summary>
                {quote.ineligible.length} plan{quote.ineligible.length === 1 ? ' is' : 's are'} not
                available for your details
              </summary>
              <ul>
                {quote.ineligible.map((p) => (
                  <li key={p.plan_id}>
                    <strong>{p.plan_name}</strong> ({p.insurer_name}) — {p.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
    </div>
  );
}
