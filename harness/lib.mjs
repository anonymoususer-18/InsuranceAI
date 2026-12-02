// Shared helpers for harness scripts (no dependencies beyond Node >= 20).
import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const IS_WIN = process.platform === 'win32';

export const services = JSON.parse(readFileSync(path.join(ROOT, 'harness', 'services.json'), 'utf8'));

export function python() {
  const venv = IS_WIN
    ? path.join(ROOT, '.venv', 'Scripts', 'python.exe')
    : path.join(ROOT, '.venv', 'bin', 'python');
  if (existsSync(venv)) return venv;
  return process.env.PYTHON ?? (IS_WIN ? 'python' : 'python3');
}

export function venvTool(name) {
  const p = IS_WIN
    ? path.join(ROOT, '.venv', 'Scripts', `${name}.exe`)
    : path.join(ROOT, '.venv', 'bin', name);
  return existsSync(p) ? p : name;
}

export const npmCmd = IS_WIN ? 'npm.cmd' : 'npm';
export const nodeBin = process.execPath;

/** Parse a .env file (KEY=VALUE, # comments). Existing process env wins. */
export function loadDotEnv(file = path.join(ROOT, '.env')) {
  const out = {};
  if (!existsSync(file)) return out;
  for (const raw of readFileSync(file, 'utf8').split('\n')) {
    const line = raw.trim();
    const eq = line.indexOf('=');
    if (!line || line.startsWith('#') || eq < 1) continue;
    const key = line.slice(0, eq).trim();
    if (!/^[A-Za-z0-9_]+$/.test(key)) continue;
    let value = line.slice(eq + 1).trim();
    const quoted = value.length >= 2 && (value[0] === '"' || value[0] === "'") && value.at(-1) === value[0];
    if (quoted) value = value.slice(1, -1);
    out[key] = value;
  }
  return out;
}

/** Run a command, capture combined output. Never throws; returns {code, output, ms}. */
export function run(cmd, args, { cwd = ROOT, env = {}, timeoutMs = 10 * 60_000, shell = false } = {}) {
  const started = Date.now();
  return new Promise((resolve) => {
    let output = '';
    let child;
    try {
      child = spawn(cmd, args, {
        cwd,
        env: { ...process.env, FORCE_COLOR: '0', NO_COLOR: '1', ...env },
        shell,
        windowsHide: true,
      });
    } catch (err) {
      resolve({ code: 127, output: String(err), ms: 0 });
      return;
    }
    const timer = setTimeout(() => {
      output += `\n[harness] timed out after ${timeoutMs} ms`;
      child.kill();
    }, timeoutMs);
    child.stdout?.on('data', (d) => (output += d));
    child.stderr?.on('data', (d) => (output += d));
    child.on('error', (err) => {
      output += `\n[harness] failed to start: ${err.message}`;
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      resolve({ code: code ?? 1, output, ms: Date.now() - started });
    });
  });
}

const COLORS = [36, 35, 33, 32, 34, 31, 96, 95, 93];
export const color = (i, text) =>
  process.stdout.isTTY && !process.env.NO_COLOR ? `\x1b[${COLORS[i % COLORS.length]}m${text}\x1b[0m` : text;
export const green = (t) => (process.stdout.isTTY ? `\x1b[32m${t}\x1b[0m` : t);
export const red = (t) => (process.stdout.isTTY ? `\x1b[31m${t}\x1b[0m` : t);
export const dim = (t) => (process.stdout.isTTY ? `\x1b[2m${t}\x1b[0m` : t);

export function table(rows, headers) {
  const all = [headers, ...rows].map((r) => r.map((c) => String(c ?? '')));
  // eslint-disable-next-line no-control-regex
  const visible = (s) => s.replace(/\x1b\[[0-9;]*m/g, '').length;
  const widths = headers.map((_, i) => Math.max(...all.map((r) => visible(r[i]))));
  const line = (r) => r.map((c, i) => c + ' '.repeat(widths[i] - visible(c))).join('  ');
  return [line(all[0]), widths.map((w) => '-'.repeat(w)).join('  '), ...all.slice(1).map(line)].join('\n');
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
