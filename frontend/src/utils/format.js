const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

export function formatINR(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) return '—';
  return inr.format(Math.round(Number(amount)));
}

/** 500000 -> "₹5 Lakh", 10000000 -> "₹1 Cr" (Indian numbering words). */
export function formatCover(amount) {
  const n = Number(amount);
  if (!Number.isFinite(n)) return '—';
  // Round to 2 dp and drop trailing zeros without a backtracking regex.
  const trim = (v) => String(Number.parseFloat(v.toFixed(2)));
  if (n >= 1e7) return `₹${trim(n / 1e7)} Cr`;
  if (n >= 1e5) return `₹${trim(n / 1e5)} Lakh`;
  return formatINR(n);
}

export function formatDate(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function titleCase(value) {
  return String(value ?? '')
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((w) => w[0].toUpperCase() + w.slice(1))
    .join(' ');
}

export function premiumPeriod(category, coverageDays) {
  if (category === 'travel') return `for ${coverageDays}-day trip`;
  return '/year';
}
