import { useCallback, useEffect, useState } from 'react';

import { endpoints } from '../api/client.js';
import { Alert, Spinner, StatusBadge } from '../components/ui.jsx';
import { formatDate, formatINR, titleCase } from '../utils/format.js';

const NEXT_ACTIONS = {
  SUBMITTED: ['UNDER_REVIEW', 'REJECTED'],
  UNDER_REVIEW: ['APPROVED', 'REJECTED'],
  APPROVED: ['SETTLED'],
};
const ACTION_LABEL = {
  UNDER_REVIEW: 'Start review',
  APPROVED: 'Approve',
  REJECTED: 'Reject',
  SETTLED: 'Mark settled',
};

function ClaimRow({ claim, onAct, busy }) {
  const [note, setNote] = useState('');
  const [approved, setApproved] = useState(String(claim.amount_claimed));
  const actions = NEXT_ACTIONS[claim.status] ?? [];

  return (
    <article className="card claim-row">
      <header>
        <div>
          <h3>
            {claim.claim_number} · {titleCase(claim.claim_type)}
          </h3>
          <p className="muted">
            Policy {claim.policy_number} · incident {formatDate(claim.incident_date)} · filed{' '}
            {formatDate(claim.created_at)}
          </p>
        </div>
        <StatusBadge status={claim.status} />
      </header>
      <p>{claim.description}</p>
      <p>
        Claimed <strong>{formatINR(claim.amount_claimed)}</strong>
        {claim.approved_amount ? (
          <>
            {' '}
            · approved <strong>{formatINR(claim.approved_amount)}</strong>
          </>
        ) : null}
      </p>
      {actions.length > 0 && (
        <div className="admin-actions">
          {actions.includes('APPROVED') && (
            <label>
              Approved amount{' '}
              <input type="number" min="1" value={approved} onChange={(e) => setApproved(e.target.value)} aria-label="Approved amount" />
            </label>
          )}
          <input placeholder="Note (required to reject)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Decision note" />
          {actions.map((a) => (
            <button
              key={a}
              type="button"
              className={`btn btn-sm ${a === 'REJECTED' ? 'btn-danger' : 'btn-primary'}`}
              disabled={busy}
              onClick={() =>
                onAct(claim, {
                  status: a,
                  note: note || undefined,
                  approved_amount: a === 'APPROVED' ? Number(approved) : undefined,
                })
              }
            >
              {ACTION_LABEL[a]}
            </button>
          ))}
        </div>
      )}
    </article>
  );
}

export default function AdminClaims() {
  const [claims, setClaims] = useState(null);
  const [filter, setFilter] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setClaims(await endpoints.claims({ all_users: true, status: filter || undefined }));
    } catch (err) {
      setError(err);
    }
  }, [filter]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (claim, body) => {
    setBusy(true);
    setError(null);
    try {
      await endpoints.transitionClaim(claim.id, body);
      await load();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="results-bar">
        <h1>Claims desk</h1>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter by status">
          <option value="">All statuses</option>
          {['SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'SETTLED', 'REJECTED', 'WITHDRAWN'].map((s) => (
            <option key={s} value={s}>
              {titleCase(s)}
            </option>
          ))}
        </select>
      </div>
      <Alert error={error} />
      {!claims && !error && <Spinner />}
      {claims?.length === 0 && <p className="muted">No claims match this filter.</p>}
      {claims?.map((c) => <ClaimRow key={c.id} claim={c} onAct={act} busy={busy} />)}
    </div>
  );
}
