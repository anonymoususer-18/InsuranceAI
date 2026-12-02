#!/usr/bin/env node
// One-time local setup: Python venv + deps, shared lib (editable), Node workspaces, .env.
import { copyFileSync, existsSync } from 'node:fs';
import path from 'node:path';

import { IS_WIN, ROOT, green, npmCmd, python, red, run, services } from './lib.mjs';

async function step(label, cmd, args, opts = {}) {
  process.stdout.write(`• ${label} … `);
  const r = await run(cmd, args, { timeoutMs: 15 * 60_000, ...opts });
  if (r.code !== 0) {
    console.log(red('failed'));
    console.log(r.output.split(/\r?\n/).slice(-30).join('\n'));
    process.exit(1);
  }
  console.log(green('ok'));
}

const venvPython = IS_WIN ? path.join(ROOT, '.venv', 'Scripts', 'python.exe') : path.join(ROOT, '.venv', 'bin', 'python');
if (!existsSync(venvPython)) {
  await step('create .venv', process.env.PYTHON ?? (IS_WIN ? 'python' : 'python3'), ['-m', 'venv', '.venv']);
}
const py = python();
await step('upgrade pip', py, ['-m', 'pip', 'install', '-q', '--upgrade', 'pip']);
await step('install service requirements', py, [
  '-m', 'pip', 'install', '-q',
  ...services.python_services.flatMap((s) => ['-r', `services/${s.name}/requirements.txt`]),
]);
await step('install shared library (editable)', py, ['-m', 'pip', 'install', '-q', '-e', 'shared/python']);
await step('install dev tools (pytest, ruff, bandit, pip-audit)', py, ['-m', 'pip', 'install', '-q', '-r', 'requirements-dev.txt']);
await step('install Node workspaces', npmCmd, ['install', '--no-fund', '--no-audit'], { shell: IS_WIN });

if (!existsSync(path.join(ROOT, '.env'))) {
  copyFileSync(path.join(ROOT, '.env.example'), path.join(ROOT, '.env'));
  console.log('• created .env from .env.example (dev-only values)');
}
console.log(green('\nSetup complete.') + ' Next: `npm run verify`, then `npm run dev`.');
