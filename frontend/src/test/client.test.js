import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, api, configureClient, endpoints } from '../api/client.js';

function mockFetch(status, body) {
  const fn = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    text: async () => (body === undefined ? '' : JSON.stringify(body)),
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('api client', () => {
  let onUnauthorized;

  beforeEach(() => {
    onUnauthorized = vi.fn();
    configureClient({ tokenGetter: () => 'tkn', onUnauthorized });
  });

  it('sends JSON with bearer token to /api', async () => {
    const fetchMock = mockFetch(201, { id: 'q1' });
    const res = await endpoints.createQuote({ category: 'health' });
    expect(res).toEqual({ id: 'q1' });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/quotes');
    expect(init.method).toBe('POST');
    expect(init.headers.Authorization).toBe('Bearer tkn');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(init.body)).toEqual({ category: 'health' });
  });

  it('does not send the token to login/register', async () => {
    const fetchMock = mockFetch(200, {});
    await endpoints.login({ email: 'a', password: 'b' });
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBeUndefined();
  });

  it('builds query strings and encodes ids', async () => {
    const fetchMock = mockFetch(200, []);
    await endpoints.claims({ all_users: true, status: undefined });
    expect(fetchMock.mock.calls[0][0]).toBe('/api/claims?all_users=true');
    await endpoints.policy('a/b');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/policies/a%2Fb');
  });

  it('throws ApiError with backend detail', async () => {
    mockFetch(409, { detail: 'quote_expired' });
    await expect(api('/x')).rejects.toMatchObject({ status: 409, detail: 'quote_expired' });
  });

  it('logs out on 401 when a token was sent', async () => {
    mockFetch(401, { detail: 'token_expired' });
    await expect(api('/x')).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledOnce();
  });

  it('maps network failures and non-JSON bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
    await expect(api('/x')).rejects.toMatchObject({ status: 0, detail: 'network_error' });
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: false, status: 502, text: async () => '<html>' }),
    );
    await expect(api('/x')).rejects.toMatchObject({ status: 502, detail: 'request_failed' });
  });
});
