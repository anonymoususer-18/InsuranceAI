import { useState } from 'react';

import { DEFAULT_FORMS, buildQuotePayload } from '../quote/payload.js';
import { Field } from './ui.jsx';

const LAKH = 100000;
const coverOptions = (values) =>
  values.map((v) => ({ value: String(v), label: v >= 100 * LAKH ? `₹${v / (100 * LAKH)} Cr` : `₹${v / LAKH} Lakh` }));

const OPTIONS = {
  healthCover: coverOptions([3, 5, 10, 25, 50, 100].map((l) => l * LAKH)),
  lifeCover: coverOptions([25, 50, 100, 200, 500].map((l) => l * LAKH)),
  travelCover: coverOptions([25, 50, 100].map((l) => l * LAKH)),
  tiers: [
    { value: '1', label: 'Metro (Tier 1)' },
    { value: '2', label: 'Tier 2 city' },
    { value: '3', label: 'Tier 3 / rural' },
  ],
  terms: [10, 15, 20, 25, 30, 35, 40].map((t) => ({ value: String(t), label: `${t} years` })),
  engines: [
    { value: '998', label: 'Up to 1000 cc' },
    { value: '1197', label: '1000–1500 cc' },
    { value: '1998', label: 'Above 1500 cc' },
  ],
  ncb: [0, 20, 25, 35, 45, 50].map((n) => ({ value: String(n), label: `${n}%` })),
  destinations: [
    { value: 'asia', label: 'Asia' },
    { value: 'europe', label: 'Europe / Schengen' },
    { value: 'usa_canada', label: 'USA & Canada' },
    { value: 'worldwide', label: 'Worldwide' },
  ],
};

function Select({ id, value, onChange, options }) {
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

function Toggle({ id, label, checked, onChange }) {
  return (
    <label className="check" htmlFor={id}>
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

export default function QuoteForm({ category, onSubmit, busy }) {
  const [form, setForm] = useState(DEFAULT_FORMS[category]);
  const [error, setError] = useState('');
  const set = (key) => (value) => setForm((f) => ({ ...f, [key]: value }));
  const input = (key, props = {}) => (
    <input id={key} value={form[key]} onChange={(e) => set(key)(e.target.value)} {...props} />
  );

  const submit = (e) => {
    e.preventDefault();
    setError('');
    try {
      onSubmit(buildQuotePayload(category, form));
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <form className="card quote-form" onSubmit={submit} noValidate>
      <div className="grid">
        {category === 'health' && (
          <>
            <Field label="Ages of people to cover" hint="e.g. 34, 31, 5 — eldest sets the price" htmlFor="member_ages">
              {input('member_ages', { inputMode: 'numeric' })}
            </Field>
            <Field label="Sum insured" htmlFor="sum_insured">
              <Select id="sum_insured" value={form.sum_insured} onChange={set('sum_insured')} options={OPTIONS.healthCover} />
            </Field>
            <Field label="City" htmlFor="city_tier">
              <Select id="city_tier" value={form.city_tier} onChange={set('city_tier')} options={OPTIONS.tiers} />
            </Field>
            <div className="toggles">
              <Toggle id="smoker" label="Anyone uses tobacco" checked={form.smoker} onChange={set('smoker')} />
              <Toggle
                id="pre_existing_conditions"
                label="Pre-existing illness (BP, diabetes…)"
                checked={form.pre_existing_conditions}
                onChange={set('pre_existing_conditions')}
              />
            </div>
          </>
        )}

        {category === 'life' && (
          <>
            <Field label="Your age" htmlFor="age">
              {input('age', { type: 'number', min: 18, max: 65 })}
            </Field>
            <Field label="Life cover" htmlFor="cover_amount">
              <Select id="cover_amount" value={form.cover_amount} onChange={set('cover_amount')} options={OPTIONS.lifeCover} />
            </Field>
            <Field label="Cover for" htmlFor="term_years">
              <Select id="term_years" value={form.term_years} onChange={set('term_years')} options={OPTIONS.terms} />
            </Field>
            <Field label="Annual income (₹)" hint="Cover can be up to 25× income" htmlFor="annual_income">
              {input('annual_income', { type: 'number', min: 100000, step: 50000 })}
            </Field>
            <div className="toggles">
              <Toggle id="smoker" label="I use tobacco" checked={form.smoker} onChange={set('smoker')} />
            </div>
          </>
        )}

        {category === 'motor' && (
          <>
            <Field label="Registration number" hint="e.g. MH12AB1234" htmlFor="registration_number">
              {input('registration_number', { autoCapitalize: 'characters' })}
            </Field>
            <Field label="Car value / IDV (₹)" htmlFor="vehicle_value">
              {input('vehicle_value', { type: 'number', min: 50000, step: 10000 })}
            </Field>
            <Field label="Car age (years)" htmlFor="vehicle_age_years">
              {input('vehicle_age_years', { type: 'number', min: 0, max: 15 })}
            </Field>
            <Field label="Engine" htmlFor="engine_cc">
              <Select id="engine_cc" value={form.engine_cc} onChange={set('engine_cc')} options={OPTIONS.engines} />
            </Field>
            <Field label="No-claim bonus" htmlFor="ncb_percent">
              <Select id="ncb_percent" value={form.ncb_percent} onChange={set('ncb_percent')} options={OPTIONS.ncb} />
            </Field>
            <Field label="City" htmlFor="city_tier">
              <Select id="city_tier" value={form.city_tier} onChange={set('city_tier')} options={OPTIONS.tiers} />
            </Field>
            <div className="toggles">
              <Toggle
                id="zero_depreciation"
                label="Add zero-depreciation cover"
                checked={form.zero_depreciation}
                onChange={set('zero_depreciation')}
              />
            </div>
          </>
        )}

        {category === 'travel' && (
          <>
            <Field label="Destination" htmlFor="destination">
              <Select id="destination" value={form.destination} onChange={set('destination')} options={OPTIONS.destinations} />
            </Field>
            <Field label="Trip length (days)" htmlFor="trip_days">
              {input('trip_days', { type: 'number', min: 1, max: 180 })}
            </Field>
            <Field label="Traveller ages" hint="e.g. 34, 32" htmlFor="traveller_ages">
              {input('traveller_ages')}
            </Field>
            <Field label="Medical cover" htmlFor="sum_insured">
              <Select id="sum_insured" value={form.sum_insured} onChange={set('sum_insured')} options={OPTIONS.travelCover} />
            </Field>
          </>
        )}
      </div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
        {busy ? 'Finding best plans…' : 'View plans'}
      </button>
    </form>
  );
}
