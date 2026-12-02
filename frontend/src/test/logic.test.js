import { describe, expect, it } from 'vitest';

import { describeError } from '../api/messages.js';
import { tokenExpiry } from '../auth/AuthContext.jsx';
import { DEFAULT_FORMS, SORTERS, buildQuotePayload, parseAges } from '../quote/payload.js';
import { formatCover, formatDate, formatINR, premiumPeriod, titleCase } from '../utils/format.js';
import { safeNext } from '../utils/safeNext.js';

describe('quote payloads', () => {
  it('builds a health payload with parsed ages and numbers', () => {
    const payload = buildQuotePayload('health', { ...DEFAULT_FORMS.health, member_ages: '40, 38 ,7' });
    expect(payload).toEqual({
      category: 'health',
      details: {
        member_ages: [40, 38, 7],
        sum_insured: 1000000,
        city_tier: 1,
        smoker: false,
        pre_existing_conditions: false,
      },
    });
  });

  it('normalises motor registration numbers', () => {
    const payload = buildQuotePayload('motor', { ...DEFAULT_FORMS.motor, registration_number: 'ka 05-mn 4321' });
    expect(payload.details.registration_number).toBe('KA05MN4321');
    expect(payload.details.zero_depreciation).toBe(true);
  });

  it.each(['life', 'travel'])('builds a %s payload from defaults', (category) => {
    const payload = buildQuotePayload(category, DEFAULT_FORMS[category]);
    expect(payload.category).toBe(category);
    Object.values(payload.details).forEach((v) => expect(v).not.toBeNaN());
  });

  it('rejects bad ages and unknown categories', () => {
    expect(() => parseAges('30, abc')).toThrow(/whole numbers/);
    expect(() => parseAges('')).toThrow();
    expect(() => parseAges('120')).toThrow();
    expect(() => parseAges('1,2,3,4,5,6,7')).toThrow(/maximum of 6/);
    expect(() => buildQuotePayload('pets', {})).toThrow(/Unknown category/);
  });

  it('sorts offers by each strategy', () => {
    const a = { total_premium: 100, insurer: { rating: 4.0, claim_settlement_ratio: 99 } };
    const b = { total_premium: 200, insurer: { rating: 4.8, claim_settlement_ratio: 95 } };
    expect([b, a].sort(SORTERS.premium)).toEqual([a, b]);
    expect([a, b].sort(SORTERS.rating)).toEqual([b, a]);
    expect([b, a].sort(SORTERS.claims)).toEqual([a, b]);
  });
});

describe('formatting', () => {
  it('formats rupees in Indian grouping', () => {
    expect(formatINR(1234567)).toBe('₹12,34,567');
    expect(formatINR(null)).toBe('—');
  });

  it('formats cover in lakh/crore', () => {
    expect(formatCover(500000)).toBe('₹5 Lakh');
    expect(formatCover(2500000)).toBe('₹25 Lakh');
    expect(formatCover(10000000)).toBe('₹1 Cr');
    expect(formatCover(15000000)).toBe('₹1.5 Cr');
    expect(formatCover(50000)).toBe('₹50,000');
    expect(formatCover('x')).toBe('—');
  });

  it('formats dates and labels', () => {
    expect(formatDate('2026-03-05T10:00:00Z')).toMatch(/2026/);
    expect(formatDate(null)).toBe('—');
    expect(formatDate('nonsense')).toBe('—');
    expect(titleCase('UNDER_REVIEW')).toBe('Under Review');
    expect(premiumPeriod('travel', 10)).toBe('for 10-day trip');
    expect(premiumPeriod('health', 365)).toBe('/year');
  });
});

describe('safeNext (open-redirect guard)', () => {
  it.each([
    ['/checkout?quote=1', '/checkout?quote=1'],
    ['https://evil.example', '/dashboard'],
    ['//evil.example', '/dashboard'],
    ['/\\evil.example', '/dashboard'],
    ['/x?u=http://evil', '/dashboard'],
    [null, '/dashboard'],
  ])('%s -> %s', (input, expected) => {
    expect(safeNext(input)).toBe(expected);
  });
});

describe('errors and tokens', () => {
  it('maps known codes and validation errors', () => {
    expect(describeError({ detail: 'invalid_credentials' })).toMatch(/incorrect/);
    expect(describeError({ detail: 'mystery' })).toMatch(/Something went wrong/);
    const validation = {
      detail: 'validation_error',
      body: { errors: [{ loc: ['body', 'details', 'age'], msg: 'too small' }] },
    };
    expect(describeError(validation)).toBe('age: too small');
    expect(describeError(null)).toBe('');
  });

  it('reads JWT expiry safely', () => {
    const payload = btoa(JSON.stringify({ exp: 2000000000 })).replace(/=+$/, '');
    expect(tokenExpiry(`h.${payload}.s`)).toBe(2000000000 * 1000);
    expect(tokenExpiry('garbage')).toBe(0);
  });
});
