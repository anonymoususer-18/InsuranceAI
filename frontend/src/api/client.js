// The ONLY module that talks to the backend. Everything goes through the gateway at /api.

const BASE = '/api';

let getToken = () => null;
let handleUnauthorized = () => {};

export function configureClient({ tokenGetter, onUnauthorized }) {
  getToken = tokenGetter ?? getToken;
  handleUnauthorized = onUnauthorized ?? handleUnauthorized;
}

export class ApiError extends Error {
  constructor(status, detail, body = null) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

function parseJson(text) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export async function api(path, { method = 'GET', body, auth = true, signal } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const token = auth ? getToken() : null;
  if (token) headers.Authorization = `Bearer ${token}`;

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError(0, 'network_error');
  }
  const text = await res.text();
  const data = text ? parseJson(text) : null;
  if (!res.ok) {
    if (res.status === 401 && token) handleUnauthorized();
    throw new ApiError(res.status, data?.detail ?? 'request_failed', data);
  }
  return data;
}

const post = (path, body, opts) => api(path, { ...opts, method: 'POST', body });
const qs = (params) => {
  const search = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''),
  ).toString();
  return search ? `?${search}` : '';
};

export const endpoints = {
  register: (body) => post('/auth/register', body, { auth: false }),
  login: (body) => post('/auth/login', body, { auth: false }),
  me: () => api('/auth/me'),

  categories: () => api('/catalog/categories', { auth: false }),
  insurers: () => api('/catalog/insurers', { auth: false }),

  createQuote: (body) => post('/quotes', body),
  getQuote: (id) => api(`/quotes/${encodeURIComponent(id)}`),

  buyPolicy: (body) => post('/policies', body),
  policies: (params = {}) => api(`/policies${qs(params)}`),
  policy: (id) => api(`/policies/${encodeURIComponent(id)}`),
  cancelPolicy: (id) => post(`/policies/${encodeURIComponent(id)}/cancel`),

  startPayment: (policyId) => post('/payments', { policy_id: policyId }),
  confirmPayment: (id, body) => post(`/payments/${encodeURIComponent(id)}/confirm`, body),
  syncPayment: (id) => post(`/payments/${encodeURIComponent(id)}/sync`),
  payments: () => api('/payments'),

  claimTypes: () => api('/claims/types'),
  fileClaim: (body) => post('/claims', body),
  claims: (params = {}) => api(`/claims${qs(params)}`),
  withdrawClaim: (id) => post(`/claims/${encodeURIComponent(id)}/withdraw`),
  transitionClaim: (id, body) => post(`/claims/${encodeURIComponent(id)}/transition`, body),

  advisorStatus: () => api('/advisor/status', { auth: false }),
  chat: (message, history) => post('/advisor/chat', { message, history }),
  recommend: (quoteId, needs) => post('/advisor/recommend', { quote_id: quoteId, needs }),

  ask: (question, category) => post('/advisor/ask', { question, category: category || null }),
  kbSearch: (q, category) => api(`/advisor/kb/search${qs({ q, category, k: 5 })}`, { auth: false }),
  kbStats: () => api('/advisor/kb/stats', { auth: false }),
};
