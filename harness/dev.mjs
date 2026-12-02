#!/usr/bin/env node
// Start the whole stack locally (no Docker): 6 FastAPI services, the gateway and the frontend.
//
//   node harness/dev.mjs               everything
//   node harness/dev.mjs --no-frontend backend + gateway only
//   node harness/dev.mjs --reload      uvicorn --reload for Python services
//
// Waits until every /health is green, prints a URL table, and streams prefixed logs.
// Ctrl+C stops all child processes.
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import path from 'node:path';

import { ROOT, color, dim, green, loadDotEnv, nodeBin, python, red, services, sleep, table } from './lib.mjs';

const args = process.argv.slice(2);
const withFrontend = !args.includes('--no-frontend');
const reload = args.includes('--reload');

const dotenv = loadDotEnv();
// Local-only defaults; real values belong in .env (never committed).
const baseEnv = {
  ENVIRONMENT: 'local',
  JWT_SECRET: 'dev-only-change-me-jwt-secret-at-least-32-chars',
  INTERNAL_SERVICE_TOKEN: 'dev-only-change-me-internal-token',
  ADMIN_EMAIL: 'admin@example.com',
  ADMIN_PASSWORD: 'dev-only-Admin@12345',
  // RAG embedding model cache shared by dev runs and the retrieval eval (downloaded once).
  RAG_MODEL_CACHE: path.join(ROOT, 'data', 'models'),
  ...dotenv,
};
for (const s of services.python_services) baseEnv[s.env] ??= `http://127.0.0.1:${s.port}`;

const dataDir = path.join(ROOT, 'data');
mkdirSync(dataDir, { recursive: true });

const children = [];
let shuttingDown = false;

function start(name, idx, cmd, cmdArgs, cwd, env = {}) {
  const child = spawn(cmd, cmdArgs, {
    cwd,
    env: { ...process.env, ...baseEnv, ...env, PYTHONUNBUFFERED: '1' },
    windowsHide: true,
  });
  const prefix = color(idx, `[${name.padEnd(15)}]`);
  const pipe = (stream) => {
    let buf = '';
    stream.on('data', (d) => {
      buf += d;
      const lines = buf.split(/\r?\n/);
      buf = lines.pop();
      for (const line of lines) if (line.trim()) process.stdout.write(`${prefix} ${line}\n`);
    });
  };
  pipe(child.stdout);
  pipe(child.stderr);
  child.on('exit', (code) => {
    if (!shuttingDown) process.stdout.write(`${prefix} ${red(`exited with code ${code}`)}\n`);
  });
  children.push(child);
  return child;
}

services.python_services.forEach((s, i) => {
  const short = s.name.replace('-service', '');
  const uvicornArgs = ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(s.port), '--no-server-header', '--log-level', 'warning'];
  if (reload) uvicornArgs.push('--reload');
  start(s.name, i, python(), uvicornArgs, path.join(ROOT, 'services', s.name), {
    DATABASE_URL: `sqlite:///${path.join(dataDir, `${short}.db`).replace(/\\/g, '/')}`,
  });
});

start('gateway', 6, nodeBin, ['src/server.js'], path.join(ROOT, 'gateway'), {
  GATEWAY_PORT: String(services.gateway.port),
  CORS_ORIGINS: `http://localhost:${services.frontend.port},http://127.0.0.1:${services.frontend.port}`,
});

if (withFrontend) {
  start('frontend', 7, nodeBin, [path.join(ROOT, 'node_modules', 'vite', 'bin', 'vite.js'), '--port', String(services.frontend.port), '--strictPort'], path.join(ROOT, 'frontend'), {
    GATEWAY_URL: `http://127.0.0.1:${services.gateway.port}`,
  });
}

function shutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  process.stdout.write('\nStopping all services…\n');
  for (const c of children) c.kill();
  setTimeout(() => process.exit(0), 1500);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);

async function healthy(url) {
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(1500) });
    return res.ok;
  } catch {
    return false;
  }
}

const targets = [
  ...services.python_services.map((s) => [s.name, `http://127.0.0.1:${s.port}/health`, `http://127.0.0.1:${s.port}/docs`]),
  ['gateway', `http://127.0.0.1:${services.gateway.port}/api/health`, `http://localhost:${services.gateway.port}/api`],
  // Vite binds "localhost" (may be IPv6 ::1), so probe by name rather than 127.0.0.1.
  ...(withFrontend ? [['frontend', `http://localhost:${services.frontend.port}/`, `http://localhost:${services.frontend.port}`]] : []),
];

const deadline = Date.now() + 90_000;
const status = new Map();
while (Date.now() < deadline && !shuttingDown) {
  await Promise.all(targets.map(async ([name, url]) => status.set(name, await healthy(url))));
  if ([...status.values()].every(Boolean)) break;
  await sleep(1000);
}

const rows = targets.map(([name, , link]) => [status.get(name) ? green('UP') : red('DOWN'), name, link]);
process.stdout.write(`\n${table(rows, ['status', 'component', 'url'])}\n\n`);
if ([...status.values()].every(Boolean)) {
  process.stdout.write(green('InsureHub is running. ') + dim(`Admin: ${baseEnv.ADMIN_EMAIL}. Press Ctrl+C to stop.\n`));
  process.stdout.write(dim('Run `npm run smoke` in another terminal for an end-to-end check.\n\n'));
} else {
  process.stdout.write(red('Some components did not become healthy — check the logs above.\n'));
}
