import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { Alert, Field, Spinner } from '../components/ui.jsx';
import { formatCover, titleCase } from '../utils/format.js';

export default function FileClaim() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const policyId = params.get('policy');
  const [policy, setPolicy] = useState(null);
  const [types, setTypes] = useState([]);
  const [form, setForm] = useState({
    claim_type: '',
    incident_date: new Date().toISOString().slice(0, 10),
    amount: '',
    description: '',
  });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!policyId) return;
    Promise.all([endpoints.policy(policyId), endpoints.claimTypes()])
      .then(([p, allTypes]) => {
        setPolicy(p);
        const forCategory = allTypes.find((t) => t.category === p.category)?.claim_types ?? [];
        setTypes(forCategory);
        setForm((f) => ({ ...f, claim_type: forCategory[0] ?? '' }));
      })
      .catch(setError);
  }, [policyId]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await endpoints.fileClaim({ ...form, policy_id: policyId, amount: Number(form.amount) });
      void navigate('/dashboard');
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  if (!policyId) {
    return (
      <div className="empty center">
        <p>Choose an active policy from your dashboard to file a claim.</p>
        <Link to="/dashboard" className="btn btn-primary">My policies</Link>
      </div>
    );
  }
  if (!policy && !error) return <Spinner />;

  return (
    <div className="narrow">
      <h1>File a claim</h1>
      {policy && (
        <p className="muted">
          {policy.plan_name} · {policy.policy_number} · cover {formatCover(policy.cover_amount)}
        </p>
      )}
      <form className="card" onSubmit={submit}>
        <div className="grid">
          <Field label="Claim type" htmlFor="claim_type">
            <select id="claim_type" value={form.claim_type} onChange={set('claim_type')}>
              {types.map((t) => (
                <option key={t} value={t}>
                  {titleCase(t)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Date of incident" htmlFor="incident_date">
            <input id="incident_date" type="date" required value={form.incident_date} onChange={set('incident_date')} />
          </Field>
          <Field label="Amount claimed (₹)" htmlFor="amount">
            <input id="amount" type="number" min="1" required value={form.amount} onChange={set('amount')} />
          </Field>
        </div>
        <Field label="What happened?" hint="At least 10 characters" htmlFor="description">
          <textarea id="description" rows={4} required minLength={10} maxLength={2000} value={form.description} onChange={set('description')} />
        </Field>
        <Alert error={error} />
        <button type="submit" className="btn btn-primary btn-lg" disabled={busy || !policy}>
          {busy ? 'Submitting…' : 'Submit claim'}
        </button>
      </form>
    </div>
  );
}
