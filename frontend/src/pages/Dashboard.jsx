import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { Alert, Spinner, StatusBadge } from '../components/ui.jsx';
import { formatCover, formatDate, formatINR, titleCase } from '../utils/format.js';

function PolicyCard({ policy, onCancel, busy }) {
  const canCancel = policy.status === 'PENDING_PAYMENT' || policy.within_free_look;
  return (
    <article className="card policy">
      <header>
        <div>
          <h3>{policy.plan_name}</h3>
          <p className="muted">
            {policy.insurer_name} · {titleCase(policy.category)} · {policy.policy_number}
          </p>
        </div>
        <StatusBadge status={policy.status} />
      </header>
      <dl className="offer-stats">
        <div>
          <dt>Cover</dt>
          <dd>{formatCover(policy.cover_amount)}</dd>
        </div>
        <div>
          <dt>Premium</dt>
          <dd>{formatINR(policy.premium)}</dd>
        </div>
        <div>
          <dt>Insured</dt>
          <dd>{policy.insured_name}</dd>
        </div>
        <div>
          <dt>Valid till</dt>
          <dd>{formatDate(policy.end_date)}</dd>
        </div>
      </dl>
      <div className="row-actions">
        {policy.status === 'PENDING_PAYMENT' && (
          <Link className="btn btn-primary btn-sm" to={`/checkout?policy=${encodeURIComponent(policy.id)}`}>
            Pay now
          </Link>
        )}
        {policy.status === 'ACTIVE' && (
          <Link className="btn btn-primary btn-sm" to={`/claims/new?policy=${encodeURIComponent(policy.id)}`}>
            File a claim
          </Link>
        )}
        {canCancel && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => onCancel(policy)}>
            {policy.status === 'ACTIVE' ? 'Cancel (free look)' : 'Discard'}
          </button>
        )}
      </div>
    </article>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [tab, setTab] = useState('policies');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [policies, claims, payments] = await Promise.all([
        endpoints.policies(),
        endpoints.claims(),
        endpoints.payments(),
      ]);
      setData({ policies, claims, payments });
    } catch (err) {
      setError(err);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const cancel = async (policy) => {
    setBusy(true);
    setError(null);
    try {
      await endpoints.cancelPolicy(policy.id);
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const withdraw = async (claim) => {
    setBusy(true);
    try {
      await endpoints.withdrawClaim(claim.id);
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (!data && !error) return <Spinner />;
  const tabs = [
    ['policies', `Policies (${data?.policies.length ?? 0})`],
    ['claims', `Claims (${data?.claims.length ?? 0})`],
    ['payments', `Payments (${data?.payments.length ?? 0})`],
  ];

  return (
    <div className="dashboard">
      <h1>Welcome, {user?.full_name}</h1>
      <Alert error={error} />
      <div className="tabs" role="tablist">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} className={tab === key ? 'active' : ''} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>

      {data && tab === 'policies' && (
        <section>
          {data.policies.length === 0 ? (
            <div className="empty card">
              <p>You have no policies yet.</p>
              <Link to="/" className="btn btn-primary">Compare plans</Link>
            </div>
          ) : (
            data.policies.map((p) => <PolicyCard key={p.id} policy={p} onCancel={cancel} busy={busy} />)
          )}
        </section>
      )}

      {data && tab === 'claims' && (
        <section>
          {data.claims.length === 0 ? (
            <div className="empty card">
              <p>No claims filed. You can file a claim from any active policy.</p>
            </div>
          ) : (
            <div className="table-scroll card">
              <table>
                <thead>
                  <tr>
                    <th>Claim</th>
                    <th>Policy</th>
                    <th>Type</th>
                    <th>Claimed</th>
                    <th>Approved</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {data.claims.map((c) => (
                    <tr key={c.id}>
                      <td>
                        {c.claim_number}
                        <div className="muted">{formatDate(c.created_at)}</div>
                      </td>
                      <td>{c.policy_number}</td>
                      <td>{titleCase(c.claim_type)}</td>
                      <td>{formatINR(c.amount_claimed)}</td>
                      <td>{c.approved_amount ? formatINR(c.approved_amount) : '—'}</td>
                      <td>
                        <StatusBadge status={c.status} />
                        {c.decision_note && <div className="muted">{c.decision_note}</div>}
                      </td>
                      <td>
                        {c.status === 'SUBMITTED' && (
                          <button type="button" className="link" disabled={busy} onClick={() => withdraw(c)}>
                            Withdraw
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {data && tab === 'payments' && (
        <section className="table-scroll card">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Policy</th>
                <th>Amount</th>
                <th>Method</th>
                <th>Reference</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data.payments.map((p) => (
                <tr key={p.id}>
                  <td>{formatDate(p.created_at)}</td>
                  <td>{p.policy_number}</td>
                  <td>{formatINR(p.amount)}</td>
                  <td>{p.method ? `${titleCase(p.method)} ${p.instrument_masked ?? ''}` : '—'}</td>
                  <td>{p.provider_ref ?? '—'}</td>
                  <td>
                    <StatusBadge status={p.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
