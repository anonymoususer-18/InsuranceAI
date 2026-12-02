import { useState } from 'react';

import { formatCover, formatINR, premiumPeriod } from '../utils/format.js';
import { Stars } from './ui.jsx';

export default function OfferCard({ offer, category, compared, onToggleCompare, onBuy, isBest }) {
  const [showBreakdown, setShowBreakdown] = useState(false);
  const { insurer } = offer;

  return (
    <article className="offer card" aria-label={`${offer.plan_name} by ${insurer.name}`}>
      {isBest && <span className="ribbon">Lowest premium</span>}
      <div className="offer-main">
        <div className="offer-insurer">
          <span className="logo" style={{ background: insurer.brand_color }} aria-hidden="true">
            {insurer.name
              .split(' ')
              .map((w) => w[0])
              .slice(0, 2)
              .join('')}
          </span>
          <div>
            <h3>{offer.plan_name}</h3>
            <p className="muted">{insurer.name}</p>
          </div>
        </div>

        <dl className="offer-stats">
          <div>
            <dt>Cover</dt>
            <dd>{formatCover(offer.cover_amount)}</dd>
          </div>
          <div>
            <dt>Claims settled</dt>
            <dd>{insurer.claim_settlement_ratio}%</dd>
          </div>
          <div>
            <dt>Rating</dt>
            <dd>
              <Stars value={insurer.rating} />
            </dd>
          </div>
          {offer.network_hospitals ? (
            <div>
              <dt>Hospitals</dt>
              <dd>{offer.network_hospitals.toLocaleString('en-IN')}</dd>
            </div>
          ) : null}
        </dl>

        <div className="offer-price">
          <strong>{formatINR(offer.total_premium)}</strong>
          <span className="muted">{premiumPeriod(category, offer.coverage_days)} · incl. GST</span>
          <button type="button" className="btn btn-primary" onClick={() => onBuy(offer)}>
            Buy now
          </button>
        </div>
      </div>

      <ul className="features">
        {offer.features.slice(0, 4).map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>

      <div className="offer-actions">
        <label className="check">
          <input
            type="checkbox"
            checked={compared}
            onChange={() => onToggleCompare(offer.id)}
            aria-label={`Compare ${offer.plan_name}`}
          />
          Add to compare
        </label>
        <button
          type="button"
          className="link"
          onClick={() => setShowBreakdown((v) => !v)}
          aria-expanded={showBreakdown}
        >
          {showBreakdown ? 'Hide' : 'Show'} premium breakdown
        </button>
      </div>

      {showBreakdown && (
        <table className="breakdown">
          <tbody>
            {offer.breakdown.map((row) => (
              <tr key={row.label}>
                <td>{row.label}</td>
                <td>{row.value}</td>
              </tr>
            ))}
            <tr>
              <td>Premium before tax</td>
              <td>{formatINR(offer.base_premium)}</td>
            </tr>
            <tr>
              <td>GST @ 18%</td>
              <td>{formatINR(offer.gst)}</td>
            </tr>
            <tr className="total">
              <td>Total</td>
              <td>{formatINR(offer.total_premium)}</td>
            </tr>
          </tbody>
        </table>
      )}
    </article>
  );
}
