import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { endpoints } from '../api/client.js';

const ICONS = { health: '🩺', life: '🛡️', motor: '🚗', travel: '✈️' };
const FALLBACK = [
  { key: 'health', title: 'Health Insurance', tagline: 'Cashless hospitalisation for your family' },
  { key: 'life', title: 'Term Life Insurance', tagline: 'Large life cover at a small yearly premium' },
  { key: 'motor', title: 'Car Insurance', tagline: 'Own-damage + third-party cover with add-ons' },
  { key: 'travel', title: 'Travel Insurance', tagline: 'Medical and trip cover abroad' },
];

export default function Home() {
  const [categories, setCategories] = useState(FALLBACK);
  const [insurers, setInsurers] = useState([]);

  useEffect(() => {
    let active = true;
    // Fallback categories stay on screen if the catalog is unreachable.
    endpoints
      .categories()
      .then((c) => active && setCategories(c))
      .catch(() => {});
    endpoints
      .insurers()
      .then((i) => active && setInsurers(i))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  return (
    <>
      <section className="hero">
        <h1>
          Compare insurance from top insurers.
          <br />
          <span className="accent">Buy in minutes.</span>
        </h1>
        <p className="lead">
          Instant quotes, transparent premium breakdowns and side-by-side comparison — no calls, no
          spam.
        </p>
      </section>

      <section className="categories" aria-label="Insurance categories">
        {categories.map((c) => (
          <Link key={c.key} to={`/quote/${c.key}`} className="card category">
            <span className="category-icon" aria-hidden="true">
              {ICONS[c.key]}
            </span>
            <h2>{c.title}</h2>
            <p className="muted">{c.tagline}</p>
            {c.plan_count ? <span className="pill">{c.plan_count} plans</span> : null}
            <span className="cta">Get quotes →</span>
          </Link>
        ))}
      </section>

      <section className="why">
        <div>
          <h3>Unbiased comparison</h3>
          <p className="muted">Sort by price, claim settlement ratio or rating. See exactly why a plan costs what it does.</p>
        </div>
        <div>
          <h3>15-day free look</h3>
          <p className="muted">Changed your mind? Cancel any policy within 15 days of purchase.</p>
        </div>
        <div>
          <h3>Claims in one place</h3>
          <p className="muted">File and track claims from your dashboard with a full status history.</p>
        </div>
      </section>

      {insurers.length > 0 && (
        <section className="partners" aria-label="Partner insurers">
          <h2>Our partner insurers</h2>
          <ul>
            {insurers.map((i) => (
              <li key={i.id}>
                <span className="logo" style={{ background: i.brand_color }} aria-hidden="true">
                  {i.name[0]}
                </span>
                {i.name}
                <small className="muted">{i.claim_settlement_ratio}% claims settled</small>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
