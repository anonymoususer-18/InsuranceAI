import http from 'node:http';

import request from 'supertest';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { blockInternal, checkHealth, createApp } from '../src/app.js';
import { ROUTES, loadConfig } from '../src/config.js';

/** Fake upstream that echoes what it received. */
function startUpstream() {
  const seen = [];
  const server = http.createServer((req, res) => {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      seen.push({ url: req.url, headers: req.headers, body });
      if (req.url === '/health') {
        res.writeHead(200, { 'content-type': 'application/json' });
        return res.end('{"status":"ok"}');
      }
      res.writeHead(200, { 'content-type': 'application/json' });
      return res.end(JSON.stringify({ url: req.url, method: req.method }));
    });
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => resolve({ server, seen, url: `http://127.0.0.1:${server.address().port}` }));
  });
}

let upstream;
let app;

beforeAll(async () => {
  upstream = await startUpstream();
  const env = { AUTH_RATE_LIMIT_PER_MINUTE: '3', AI_RATE_LIMIT_PER_MINUTE: '2', CORS_ORIGINS: 'http://localhost:5173' };
  for (const r of ROUTES) env[r.env] = upstream.url;
  env.CLAIMS_SERVICE_URL = 'http://127.0.0.1:1'; // nothing listens here -> simulates an outage
  app = createApp(loadConfig(env));
});

afterAll(() => upstream.server.close());

describe('config', () => {
  it('defaults targets to localhost ports', () => {
    const cfg = loadConfig({});
    expect(cfg.port).toBe(8080);
    expect(cfg.services.find((s) => s.name === 'quote-service').target).toBe('http://localhost:8003');
    expect(cfg.services).toHaveLength(7);
    expect(cfg.services.find((s) => s.name === 'advisor-service').timeoutMs).toBe(120_000);
  });
});

describe('routing', () => {
  it('forwards the full path and query to the owning service', async () => {
    const res = await request(app).get('/api/catalog/plans?category=health');
    expect(res.status).toBe(200);
    expect(res.body.url).toBe('/api/catalog/plans?category=health');
  });

  it('forwards bare prefixes (POST /api/quotes)', async () => {
    const res = await request(app).post('/api/quotes').send({ category: 'health' });
    expect(res.status).toBe(200);
    expect(res.body).toEqual({ url: '/api/quotes', method: 'POST' });
    expect(upstream.seen.at(-1).body).toContain('health');
  });

  it('propagates a safe client request id and generates one otherwise', async () => {
    const res = await request(app).get('/api/catalog/insurers').set('X-Request-ID', 'trace-1');
    expect(res.headers['x-request-id']).toBe('trace-1');
    expect(upstream.seen.at(-1).headers['x-request-id']).toBe('trace-1');
    const bad = await request(app).get('/api/catalog/insurers').set('X-Request-ID', '<script>');
    expect(bad.headers['x-request-id']).not.toBe('<script>');
  });

  it('strips client-supplied internal tokens', async () => {
    await request(app).get('/api/policies/p1').set('X-Internal-Token', 'forged');
    expect(upstream.seen.at(-1).headers['x-internal-token']).toBeUndefined();
  });

  it('does not route lookalike prefixes', async () => {
    const res = await request(app).get('/api/quotesXYZ');
    expect(res.status).toBe(404);
  });

  it('returns 502 JSON when an upstream is down', async () => {
    const res = await request(app).get('/api/claims');
    expect(res.status).toBe(502);
    expect(res.body).toEqual({ detail: 'upstream_unavailable', upstream: 'claims-service' });
  });

  it('returns JSON 404 for unknown routes', async () => {
    const res = await request(app).get('/nope');
    expect(res.status).toBe(404);
    expect(res.body.detail).toBe('not_found');
  });
});

describe('security', () => {
  it.each([
    '/internal/policies/p1/activate',
    '/api/policies/../internal/policies/p1/activate',
    '/api/policies/%2e%2e/internal/x',
    '/api/policies/%2Finternal%2Fx',
  ])('blocks %s', async (path) => {
    const res = await request(app).post(path);
    expect(res.status).toBe(404);
  });

  it('rejects malformed percent-encoding', async () => {
    const res = await request(app).get('/api/catalog/%E0%A4%A');
    expect(res.status).toBe(400);
  });

  it('sets security headers and hides the framework', async () => {
    const res = await request(app).get('/health');
    expect(res.headers['x-content-type-options']).toBe('nosniff');
    expect(res.headers['content-security-policy']).toContain("default-src 'none'");
    expect(res.headers['x-powered-by']).toBeUndefined();
  });

  it('allows configured CORS origin only', async () => {
    const ok = await request(app).options('/api/catalog/plans').set('Origin', 'http://localhost:5173');
    expect(ok.headers['access-control-allow-origin']).toBe('http://localhost:5173');
    const evil = await request(app).options('/api/catalog/plans').set('Origin', 'https://evil.example');
    expect(evil.headers['access-control-allow-origin']).toBeUndefined();
  });

  it('rejects oversized bodies', async () => {
    const res = await request(app)
      .post('/api/quotes')
      .set('Content-Type', 'application/json')
      .send(JSON.stringify({ blob: 'x'.repeat(1024 * 1024 + 10) }));
    expect(res.status).toBe(413);
  });

  it('rate limits login attempts', async () => {
    const statuses = [];
    for (let i = 0; i < 5; i += 1) {
      const res = await request(app).post('/api/auth/login').send({});
      statuses.push(res.status);
    }
    expect(statuses.slice(0, 3)).toEqual([200, 200, 200]);
    expect(statuses.at(-1)).toBe(429);
  });
});

describe('AI endpoints', () => {
  it('rate limits AI chat more strictly than other routes', async () => {
    const statuses = [];
    for (let i = 0; i < 4; i += 1) {
      statuses.push((await request(app).post('/api/advisor/chat').send({ message: 'hi' })).status);
    }
    expect(statuses.slice(0, 2)).toEqual([200, 200]);
    expect(statuses.at(-1)).toBe(429);
    // non-AI advisor routes are not affected
    expect((await request(app).get('/api/advisor/status')).status).toBe(200);
  });
});

describe('health', () => {
  it('aggregates downstream health', async () => {
    const res = await request(app).get('/api/health');
    expect(res.status).toBe(503);
    expect(res.body.services['auth-service']).toBe('up');
    expect(res.body.services['claims-service']).toBe('down');
  });

  it('reports ok when everything is up', async () => {
    const fakeFetch = async () => ({ ok: true });
    const result = await checkHealth([{ name: 'a', target: 'x' }], 100, fakeFetch);
    expect(result).toEqual({ status: 'ok', services: { a: 'up' } });
  });

  it('reports degraded for non-2xx', async () => {
    const result = await checkHealth([{ name: 'a', target: 'x' }], 100, async () => ({ ok: false }));
    expect(result.services.a).toBe('degraded');
  });
});

describe('blockInternal unit', () => {
  it('passes normal paths through', () => {
    let called = false;
    blockInternal({ path: '/api/claims' }, {}, () => {
      called = true;
    });
    expect(called).toBe(true);
  });
});
