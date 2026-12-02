import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { Alert, Field, Spinner, StatusBadge } from '../components/ui.jsx';
import { formatCover, formatDate, formatINR, premiumPeriod } from '../utils/format.js';

const STEPS = ['Your details', 'Payment', 'Done'];

function Steps({ current }) {
  return (
    <ol className="steps" aria-label="Checkout progress">
      {STEPS.map((label, i) => (
        <li key={label} className={i === current ? 'active' : i < current ? 'done' : ''} aria-current={i === current ? 'step' : undefined}>
          <span>{i + 1}</span> {label}
        </li>
      ))}
    </ol>
  );
}

function InsuredForm({ offer, category, user, onSubmit, busy }) {
  const [form, setForm] = useState({
    full_name: user?.full_name ?? '',
    date_of_birth: '',
    email: user?.email ?? '',
    phone: user?.phone ?? '',
    nominee_name: '',
    nominee_relation: 'spouse',
  });
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const needsNominee = category === 'life';

  const submit = (e) => {
    e.preventDefault();
    const insured = { ...form };
    if (!insured.nominee_name) {
      delete insured.nominee_name;
      delete insured.nominee_relation;
    }
    onSubmit(insured);
  };

  return (
    <form className="card" onSubmit={submit}>
      <h2>Who is being insured?</h2>
      <div className="grid">
        <Field label="Full name (as per ID)" htmlFor="full_name">
          <input id="full_name" required value={form.full_name} onChange={set('full_name')} />
        </Field>
        <Field label="Date of birth" htmlFor="date_of_birth">
          <input id="date_of_birth" type="date" required value={form.date_of_birth} onChange={set('date_of_birth')} />
        </Field>
        <Field label="Email" htmlFor="ins_email">
          <input id="ins_email" type="email" required value={form.email} onChange={set('email')} />
        </Field>
        <Field label="Mobile" htmlFor="ins_phone">
          <input id="ins_phone" inputMode="numeric" required value={form.phone} onChange={set('phone')} />
        </Field>
        <Field label={`Nominee name${needsNominee ? '' : ' (optional)'}`} htmlFor="nominee_name">
          <input id="nominee_name" required={needsNominee} value={form.nominee_name} onChange={set('nominee_name')} />
        </Field>
        <Field label="Nominee relation" htmlFor="nominee_relation">
          <select id="nominee_relation" value={form.nominee_relation} onChange={set('nominee_relation')}>
            {['spouse', 'child', 'parent', 'sibling', 'other'].map((r) => (
              <option key={r} value={r}>
                {r[0].toUpperCase() + r.slice(1)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
        {busy ? 'Creating policy…' : `Continue to pay ${formatINR(offer.total_premium)}`}
      </button>
    </form>
  );
}

const DEMO_INSTRUMENTS = {
  upi: [
    { value: 'demo@okbank', label: 'demo@okbank (succeeds)' },
    { value: 'decline@okbank', label: 'decline@okbank (declined)' },
  ],
  card: [
    { value: 'tok_visa_success', label: 'Saved Visa •• 4242 (succeeds)' },
    { value: 'tok_visa_fail', label: 'Saved Visa •• 0002 (declined)' },
  ],
  netbanking: [
    { value: 'bank_hdfc', label: 'Demo Bank A' },
    { value: 'bank_icici', label: 'Demo Bank B' },
  ],
};

function PaymentForm({ payment, onPay, busy }) {
  const [method, setMethod] = useState('upi');
  const [instrument, setInstrument] = useState(DEMO_INSTRUMENTS.upi[0].value);

  const choose = (m) => {
    setMethod(m);
    setInstrument(DEMO_INSTRUMENTS[m][0].value);
  };

  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        onPay({ method, instrument_token: instrument });
      }}
    >
      <h2>Pay {formatINR(payment.amount)}</h2>
      <p className="muted">
        Demo payment gateway — no real money moves. Card details are never entered here; payments
        use tokens from the (simulated) provider.
      </p>
      <fieldset className="methods">
        <legend>Payment method</legend>
        {[
          ['upi', 'UPI'],
          ['card', 'Saved card'],
          ['netbanking', 'Net banking'],
        ].map(([value, label]) => (
          <label key={value} className={`method ${method === value ? 'selected' : ''}`}>
            <input type="radio" name="method" value={value} checked={method === value} onChange={() => choose(value)} />
            {label}
          </label>
        ))}
      </fieldset>
      <Field label="Pay using" htmlFor="instrument">
        <select id="instrument" value={instrument} onChange={(e) => setInstrument(e.target.value)}>
          {DEMO_INSTRUMENTS[method].map((i) => (
            <option key={i.value} value={i.value}>
              {i.label}
            </option>
          ))}
        </select>
      </Field>
      {payment.status === 'FAILED' && (
        <div className="alert alert-error" role="alert">
          Payment attempt {payment.attempts} was declined ({payment.failure_reason?.replace(/_/g, ' ')}). Try another method.
        </div>
      )}
      <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
        {busy ? 'Processing…' : `Pay ${formatINR(payment.amount)}`}
      </button>
    </form>
  );
}

export default function Checkout() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const quoteId = params.get('quote');
  const offerId = params.get('offer');
  const resumePolicyId = params.get('policy');

  const [quote, setQuote] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [payment, setPayment] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        if (resumePolicyId) {
          const p = await endpoints.policy(resumePolicyId);
          if (cancelled) return;
          setPolicy(p);
          if (p.status === 'PENDING_PAYMENT') setPayment(await endpoints.startPayment(p.id));
        } else if (quoteId) {
          const q = await endpoints.getQuote(quoteId);
          if (!cancelled) setQuote(q);
        }
      } catch (err) {
        if (!cancelled) setError(err);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [quoteId, resumePolicyId]);

  const offer = quote?.offers.find((o) => o.id === offerId);
  const category = quote?.category ?? policy?.category;

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const createPolicy = (insured) =>
    run(async () => {
      const p = await endpoints.buyPolicy({ quote_id: quote.id, offer_id: offer.id, insured });
      setPolicy(p);
      setPayment(await endpoints.startPayment(p.id));
    });

  const pay = (body) =>
    run(async () => {
      const result = await endpoints.confirmPayment(payment.id, body);
      setPayment(result);
      if (result.status === 'SUCCESS') setPolicy(await endpoints.policy(policy.id));
    });

  const retryActivation = () =>
    run(async () => {
      const result = await endpoints.syncPayment(payment.id);
      setPayment(result);
      setPolicy(await endpoints.policy(policy.id));
    });

  if (loading) return <Spinner />;
  if (!resumePolicyId && (!quote || !offer)) {
    return (
      <div className="empty center">
        <Alert error={error ?? { detail: 'offer_not_in_quote' }} />
        <Link to="/" className="btn btn-primary">Start a new quote</Link>
      </div>
    );
  }

  const done = payment?.status === 'SUCCESS';
  const step = done ? 2 : policy ? 1 : 0;
  const summary = offer
    ? { plan: offer.plan_name, insurer: offer.insurer.name, cover: offer.cover_amount, premium: offer.total_premium, days: offer.coverage_days }
    : policy && { plan: policy.plan_name, insurer: policy.insurer_name, cover: policy.cover_amount, premium: policy.premium, days: policy.coverage_days };

  return (
    <div className="checkout">
      <h1>Checkout</h1>
      <Steps current={step} />
      <div className="checkout-grid">
        <div>
          <Alert error={error} />
          {step === 0 && <InsuredForm offer={offer} category={category} user={user} onSubmit={createPolicy} busy={busy} />}
          {step === 1 && payment && <PaymentForm payment={payment} onPay={pay} busy={busy} />}
          {step === 1 && !payment && policy && (
            <Alert kind="info">
              This policy is {policy.status.toLowerCase().replace('_', ' ')} and needs no payment.
            </Alert>
          )}
          {step === 2 && (
            <div className="card success">
              <h2>🎉 You&apos;re covered!</h2>
              <p>
                Policy <strong>{policy.policy_number}</strong> is <StatusBadge status={policy.status} />
              </p>
              {policy.status === 'ACTIVE' ? (
                <p className="muted">
                  Cover from {formatDate(policy.start_date)} to {formatDate(policy.end_date)}. Payment ref{' '}
                  {payment.provider_ref}.
                </p>
              ) : (
                <>
                  <p className="muted">Payment received; policy activation is still in progress.</p>
                  <button type="button" className="btn btn-ghost" onClick={retryActivation} disabled={busy}>
                    Refresh activation
                  </button>
                </>
              )}
              <Link to="/dashboard" className="btn btn-primary">Go to my policies</Link>
            </div>
          )}
        </div>
        {summary && (
          <aside className="card summary" aria-label="Order summary">
            <h3>{summary.plan}</h3>
            <p className="muted">{summary.insurer}</p>
            <dl>
              <dt>Cover</dt>
              <dd>{formatCover(summary.cover)}</dd>
              <dt>Premium</dt>
              <dd>
                {formatINR(summary.premium)} <small className="muted">{premiumPeriod(category, summary.days)}</small>
              </dd>
            </dl>
            {policy && <p className="muted">Policy no. {policy.policy_number}</p>}
          </aside>
        )}
      </div>
    </div>
  );
}
