import { describeError } from '../api/messages.js';

export function Alert({ error, kind = 'error', children }) {
  const text = children ?? describeError(error);
  if (!text) return null;
  return (
    <div className={`alert alert-${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      {text}
    </div>
  );
}

export function Spinner({ label = 'Loading…' }) {
  return (
    <div className="spinner" role="status" aria-live="polite">
      <span className="spinner-dot" aria-hidden="true" />
      {label}
    </div>
  );
}

const STATUS_TONE = {
  ACTIVE: 'green',
  SUCCESS: 'green',
  APPROVED: 'green',
  SETTLED: 'green',
  PENDING_PAYMENT: 'amber',
  CREATED: 'amber',
  SUBMITTED: 'blue',
  UNDER_REVIEW: 'blue',
  CANCELLED: 'grey',
  EXPIRED: 'grey',
  WITHDRAWN: 'grey',
  FAILED: 'red',
  REJECTED: 'red',
};

export function StatusBadge({ status }) {
  return (
    <span className={`badge badge-${STATUS_TONE[status] ?? 'grey'}`}>
      {String(status).replace(/_/g, ' ').toLowerCase()}
    </span>
  );
}

export function Field({ label, hint, children, htmlFor }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && <small className="hint">{hint}</small>}
    </div>
  );
}

export function Stars({ value }) {
  return (
    <span className="stars" aria-label={`Rated ${value} out of 5`}>
      ★ {Number(value).toFixed(1)}
    </span>
  );
}
