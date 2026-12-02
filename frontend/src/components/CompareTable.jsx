import { formatCover, formatINR } from '../utils/format.js';

export default function CompareTable({ offers, onRemove, onBuy }) {
  if (offers.length < 2) return null;
  const allFeatures = [...new Set(offers.flatMap((o) => o.features))];
  const rows = [
    ['Premium (incl. GST)', (o) => formatINR(o.total_premium)],
    ['Cover', (o) => formatCover(o.cover_amount)],
    ['Claim settlement ratio', (o) => `${o.insurer.claim_settlement_ratio}%`],
    ['Insurer rating', (o) => `★ ${o.insurer.rating}`],
    ['Network hospitals', (o) => (o.network_hospitals ? o.network_hospitals.toLocaleString('en-IN') : '—')],
  ];

  return (
    <section className="card compare" aria-label="Plan comparison">
      <h2>Compare plans</h2>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">Feature</th>
              {offers.map((o) => (
                <th scope="col" key={o.id}>
                  {o.plan_name}
                  <div className="muted">{o.insurer.name}</div>
                  <button type="button" className="link" onClick={() => onRemove(o.id)}>
                    Remove
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, fn]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                {offers.map((o) => (
                  <td key={o.id}>{fn(o)}</td>
                ))}
              </tr>
            ))}
            {allFeatures.map((feature) => (
              <tr key={feature}>
                <th scope="row">{feature}</th>
                {offers.map((o) => (
                  <td key={o.id} aria-label={o.features.includes(feature) ? 'Included' : 'Not included'}>
                    {o.features.includes(feature) ? '✓' : '—'}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <th scope="row" />
              {offers.map((o) => (
                <td key={o.id}>
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => onBuy(o)}>
                    Buy
                  </button>
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
