import { randomUUID } from 'node:crypto';

import cors from 'cors';
import express from 'express';
import rateLimit from 'express-rate-limit';
import helmet from 'helmet';
import { createProxyMiddleware } from 'http-proxy-middleware';

const SAFE_REQUEST_ID = /^[A-Za-z0-9\-_.]{1,64}$/;

function log(level, msg, fields = {}) {
  if (process.env.NODE_ENV === 'test') return;
  process.stdout.write(
    `${JSON.stringify({ ts: new Date().toISOString(), level, service: 'gateway', msg, ...fields })}\n`,
  );
}

export function requestId(req, res, next) {
  const incoming = req.get('x-request-id');
  req.id = incoming && SAFE_REQUEST_ID.test(incoming) ? incoming : randomUUID();
  res.set('X-Request-ID', req.id);
  const started = process.hrtime.bigint();
  res.on('finish', () => {
    log('INFO', 'request', {
      request_id: req.id,
      method: req.method,
      path: req.originalUrl.split('?')[0],
      status: res.statusCode,
      duration_ms: Number(process.hrtime.bigint() - started) / 1e6,
    });
  });
  next();
}

/** Block anything that could reach service-to-service endpoints or escape a route prefix. */
export function blockInternal(req, res, next) {
  let decoded;
  try {
    decoded = decodeURIComponent(req.path).toLowerCase();
  } catch {
    return res.status(400).json({ detail: 'bad_request' });
  }
  if (decoded.includes('/internal') || decoded.includes('..') || decoded.includes('\\')) {
    return res.status(404).json({ detail: 'not_found' });
  }
  return next();
}

export function bodyLimit(maxBytes) {
  return (req, res, next) => {
    const length = Number(req.get('content-length') ?? 0);
    if (length > maxBytes) return res.status(413).json({ detail: 'payload_too_large' });
    return next();
  };
}

export async function checkHealth(services, timeoutMs, fetchImpl = fetch) {
  const results = await Promise.all(
    services.map(async (svc) => {
      try {
        const res = await fetchImpl(`${svc.target}/health`, {
          signal: AbortSignal.timeout(timeoutMs),
        });
        return [svc.name, res.ok ? 'up' : 'degraded'];
      } catch {
        return [svc.name, 'down'];
      }
    }),
  );
  const services_ = Object.fromEntries(results);
  const allUp = Object.values(services_).every((s) => s === 'up');
  return { status: allUp ? 'ok' : 'degraded', services: services_ };
}

export function createApp(config, { fetchImpl = fetch } = {}) {
  const app = express();
  app.disable('x-powered-by');
  if (config.trustProxy) app.set('trust proxy', 1);

  app.use(requestId);
  app.use(
    helmet({
      contentSecurityPolicy: { directives: { defaultSrc: ["'none'"], frameAncestors: ["'none'"] } },
      crossOriginResourcePolicy: { policy: 'same-site' },
    }),
  );
  app.use(
    cors({
      origin: (origin, cb) => cb(null, !origin || config.corsOrigins.includes(origin)),
      methods: ['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
      allowedHeaders: ['Authorization', 'Content-Type', 'X-Request-ID'],
      exposedHeaders: ['X-Request-ID'],
      maxAge: 600,
    }),
  );

  const limiter = (limit) =>
    rateLimit({
      windowMs: 60_000,
      limit,
      standardHeaders: 'draft-7',
      legacyHeaders: false,
      handler: (_req, res) => res.status(429).json({ detail: 'rate_limited' }),
    });
  app.use(limiter(config.globalRateLimit));
  app.use(['/api/auth/login', '/api/auth/register'], limiter(config.authRateLimit));
  app.use(['/api/advisor/chat', '/api/advisor/recommend'], limiter(config.aiRateLimit));

  app.use(blockInternal);
  app.use(bodyLimit(config.maxBodyBytes));

  app.get('/health', (_req, res) => res.json({ status: 'ok', service: 'gateway' }));
  app.get('/api/health', async (_req, res) => {
    const health = await checkHealth(config.services, config.healthTimeoutMs, fetchImpl);
    res.status(health.status === 'ok' ? 200 : 503).json(health);
  });

  for (const svc of config.services) {
    app.use(
      createProxyMiddleware({
        target: svc.target,
        changeOrigin: true,
        pathFilter: (path) => path === svc.prefix || path.startsWith(`${svc.prefix}/`) || path.startsWith(`${svc.prefix}?`),
        proxyTimeout: svc.timeoutMs ?? 10_000,
        timeout: svc.timeoutMs ?? 10_000,
        on: {
          proxyReq: (proxyReq, req) => {
            proxyReq.setHeader('X-Request-ID', req.id);
            proxyReq.removeHeader('X-Internal-Token'); // never let clients forge internal auth
          },
          error: (err, req, res) => {
            log('WARN', 'upstream_error', { request_id: req.id, upstream: svc.name, error: err.code });
            if (!res.headersSent && typeof res.status === 'function') {
              res.status(502).json({ detail: 'upstream_unavailable', upstream: svc.name });
            } else {
              res.end();
            }
          },
        },
      }),
    );
  }

  app.use((_req, res) => res.status(404).json({ detail: 'not_found' }));
  // eslint-disable-next-line no-unused-vars
  app.use((err, req, res, _next) => {
    log('ERROR', 'unhandled_error', { request_id: req.id, error: String(err?.message ?? err) });
    res.status(500).json({ detail: 'internal_error' });
  });
  return app;
}
