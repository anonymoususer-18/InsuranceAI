// Route table. Keep in sync with harness/services.json (harness/arch_check.py enforces it).
export const ROUTES = [
  { name: 'auth-service', prefix: '/api/auth', env: 'AUTH_SERVICE_URL', port: 8001 },
  { name: 'catalog-service', prefix: '/api/catalog', env: 'CATALOG_SERVICE_URL', port: 8002 },
  { name: 'quote-service', prefix: '/api/quotes', env: 'QUOTE_SERVICE_URL', port: 8003 },
  { name: 'policy-service', prefix: '/api/policies', env: 'POLICY_SERVICE_URL', port: 8004 },
  { name: 'payment-service', prefix: '/api/payments', env: 'PAYMENT_SERVICE_URL', port: 8005 },
  { name: 'claims-service', prefix: '/api/claims', env: 'CLAIMS_SERVICE_URL', port: 8006 },
  // AI calls (tool loops) can take tens of seconds: longer upstream timeout.
  { name: 'advisor-service', prefix: '/api/advisor', env: 'ADVISOR_SERVICE_URL', port: 8007, timeoutMs: 120_000 },
];

const toInt = (value, fallback) => {
  const n = Number.parseInt(value ?? '', 10);
  return Number.isFinite(n) ? n : fallback;
};

export function loadConfig(env = process.env) {
  return {
    port: toInt(env.GATEWAY_PORT, 8080),
    corsOrigins: (env.CORS_ORIGINS ?? 'http://localhost:5173')
      .split(',')
      .map((o) => o.trim())
      .filter(Boolean),
    globalRateLimit: toInt(env.RATE_LIMIT_PER_MINUTE, 300),
    authRateLimit: toInt(env.AUTH_RATE_LIMIT_PER_MINUTE, 10),
    aiRateLimit: toInt(env.AI_RATE_LIMIT_PER_MINUTE, 20), // AI calls cost money: cap per client
    maxBodyBytes: toInt(env.MAX_BODY_BYTES, 1024 * 1024),
    healthTimeoutMs: toInt(env.HEALTH_TIMEOUT_MS, 1500),
    trustProxy: env.TRUST_PROXY === 'true',
    services: ROUTES.map((r) => ({
      ...r,
      target: env[r.env] ?? `http://localhost:${r.port}`,
    })),
  };
}
