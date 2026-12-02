import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { formatINR } from '../utils/format.js';
import { Alert } from './ui.jsx';

const PLACEHOLDERS = {
  health: 'e.g. My father has diabetes, we want no room-rent limit and a big hospital network',
  life: 'e.g. Want to cover my home loan, prefer an insurer with a strong claim record',
  motor: 'e.g. New car, I want zero depreciation and roadside assistance',
  travel: 'e.g. Backpacking in Europe, worried about lost baggage and cancellations',
};

export default function AiRecommendation({ quote, onBuy }) {
  const { isAuthenticated } = useAuth();
  const location = useLocation();
  const [needs, setNeeds] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (!quote.offers.length) return null;

  if (!isAuthenticated) {
    const next = encodeURIComponent(`${location.pathname}?quote=${quote.id}`);
    return (
      <section className="card ai-panel" aria-label="AI recommendation">
        <h2>✨ Not sure which to pick?</h2>
        <p className="muted">
          <Link to={`/login?next=${next}`}>Log in</Link> to get a personalised AI recommendation
          for these plans.
        </p>
      </section>
    );
  }

  const ask = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setResult(await endpoints.recommend(quote.id, needs));
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const offerById = Object.fromEntries(quote.offers.map((o) => [o.id, o]));

  return (
    <section className="card ai-panel" aria-label="AI recommendation">
      <h2>✨ Get a personalised recommendation</h2>
      <form onSubmit={ask}>
        <label htmlFor="ai-needs">What matters most to you? (optional)</label>
        <textarea
          id="ai-needs"
          rows={2}
          maxLength={500}
          placeholder={PLACEHOLDERS[quote.category]}
          value={needs}
          onChange={(e) => setNeeds(e.target.value)}
        />
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? 'Analysing plans…' : 'Recommend the best plans for me'}
        </button>
      </form>
      <Alert error={error} />

      {result && (
        <div className="ai-result" aria-live="polite">
          <p className="ai-summary">
            {result.summary}{' '}
            <span className={`mode-badge ${result.mode}`}>
              {result.mode === 'ai' ? 'AI · Claude' : 'Rule-based (AI offline)'}
            </span>
          </p>
          <ol className="ai-picks">
            {result.picks.map((p) => (
              <li key={p.offer_id} className="ai-pick">
                <div className="ai-pick-head">
                  <span className="pill">#{p.rank} {p.headline}</span>
                  <strong>{p.plan_name}</strong>
                  <span className="muted">{p.insurer_name}</span>
                  <strong className="ai-price">{formatINR(p.total_premium)}</strong>
                </div>
                <ul className="why">
                  {p.why.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
                {p.watch_out.length > 0 && (
                  <ul className="watch">
                    {p.watch_out.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                )}
                {offerById[p.offer_id] && (
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => onBuy(offerById[p.offer_id])}>
                    Buy {p.plan_name}
                  </button>
                )}
              </li>
            ))}
          </ol>
          {result.questions_to_consider.length > 0 && (
            <div className="ai-questions">
              <strong>Before you buy, consider:</strong>
              <ul>
                {result.questions_to_consider.map((q) => (
                  <li key={q}>{q}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
