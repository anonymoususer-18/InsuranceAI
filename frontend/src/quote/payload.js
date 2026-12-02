// Turns form state into the quote-service request body. Pure + unit tested.

export const DEFAULT_FORMS = {
  health: {
    member_ages: '32, 30',
    sum_insured: '1000000',
    city_tier: '1',
    smoker: false,
    pre_existing_conditions: false,
  },
  life: {
    age: '30',
    cover_amount: '10000000',
    term_years: '30',
    annual_income: '1200000',
    smoker: false,
  },
  motor: {
    registration_number: 'MH12AB1234',
    vehicle_value: '650000',
    vehicle_age_years: '2',
    engine_cc: '1197',
    ncb_percent: '20',
    zero_depreciation: true,
    city_tier: '1',
  },
  travel: {
    destination: 'europe',
    trip_days: '10',
    traveller_ages: '34, 32',
    sum_insured: '5000000',
  },
};

export function parseAges(text) {
  const parts = String(text)
    .split(/[\s,]+/)
    .map((p) => p.trim())
    .filter(Boolean);
  const ages = parts.map((p) => Number(p));
  if (!ages.length || ages.some((a) => !Number.isInteger(a) || a < 0 || a > 99)) {
    throw new Error('Enter ages as whole numbers between 0 and 99, separated by commas');
  }
  if (ages.length > 6) throw new Error('A maximum of 6 people can be covered');
  return ages;
}

const int = (v) => Number.parseInt(v, 10);

export function buildQuotePayload(category, form) {
  switch (category) {
    case 'health':
      return {
        category,
        details: {
          member_ages: parseAges(form.member_ages),
          sum_insured: int(form.sum_insured),
          city_tier: int(form.city_tier),
          smoker: Boolean(form.smoker),
          pre_existing_conditions: Boolean(form.pre_existing_conditions),
        },
      };
    case 'life':
      return {
        category,
        details: {
          age: int(form.age),
          cover_amount: int(form.cover_amount),
          term_years: int(form.term_years),
          annual_income: int(form.annual_income),
          smoker: Boolean(form.smoker),
        },
      };
    case 'motor':
      return {
        category,
        details: {
          registration_number: String(form.registration_number).replace(/[\s-]/g, '').toUpperCase(),
          vehicle_value: int(form.vehicle_value),
          vehicle_age_years: int(form.vehicle_age_years),
          engine_cc: int(form.engine_cc),
          ncb_percent: int(form.ncb_percent),
          zero_depreciation: Boolean(form.zero_depreciation),
          city_tier: int(form.city_tier),
        },
      };
    case 'travel':
      return {
        category,
        details: {
          destination: form.destination,
          trip_days: int(form.trip_days),
          traveller_ages: parseAges(form.traveller_ages),
          sum_insured: int(form.sum_insured),
        },
      };
    default:
      throw new Error(`Unknown category: ${category}`);
  }
}

export const SORTERS = {
  premium: (a, b) => a.total_premium - b.total_premium,
  rating: (a, b) => b.insurer.rating - a.insurer.rating || a.total_premium - b.total_premium,
  claims: (a, b) =>
    b.insurer.claim_settlement_ratio - a.insurer.claim_settlement_ratio ||
    a.total_premium - b.total_premium,
};
