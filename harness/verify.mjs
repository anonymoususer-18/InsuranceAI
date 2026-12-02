#!/usr/bin/env node
// The single "is it done?" command for humans and agents.
//
//   node harness/verify.mjs            full: lint, arch, tests+coverage, build, security
//   node harness/verify.mjs --quick    inner loop: lint, arch, tests (no coverage/audits/build)
//   node harness/verify.mjs --only test[,arch]   run stages whose id starts with these prefixes
//   node harness/verify.mjs --service quote-service   restrict python tests to one service
//
// Prints a compact table and, for failures, the tail of the failing output. Writes
// reports/verify.json. Exit code 0 only if every stage passed.
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import { ROOT, dim, green, nodeBin, npmCmd, python, red, run, services, table, venvTool } from './lib.mjs';

const args = process.argv.slice(2);
const quick = args.includes('--quick');
const argValue = (flag) => {
  const i = args.indexOf(flag);
  return i >= 0 ? args[i + 1] : undefined;
};
const only = argValue('--only')?.split(',');
const onlyService = argValue('--service');

const PY = python();
const pyServices = services.python_services
  .map((s) => s.name)
  .filter((n) => !onlyService || n === onlyService);

/** A stage: id, group (stages in the same group run in parallel), command. */
const stages = [
  { id: 'lint:ruff', group: 1, cmd: venvTool('ruff'), args: ['check', 'services', 'shared', 'harness', '.claude/hooks'] },
  { id: 'lint:format', group: 1, cmd: venvTool('ruff'), args: ['format', '--check', 'services', 'shared', 'harness', '.claude/hooks'] },
  { id: 'arch', group: 1, cmd: PY, args: ['harness/arch_check.py'] },
  ...pyServices.map((name) => ({
    id: `test:${name}`,
    group: 2,
    cmd: PY,
    cwd: path.join(ROOT, 'services', name),
    args: quick
      ? ['-m', 'pytest', '-q', '-p', 'no:cacheprovider']
      : ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--cov=app', '--cov-report=xml:coverage.xml', '--cov-report=term:skip-covered', '--cov-fail-under=85'],
  })),
  { id: 'test:harness', group: 2, cmd: PY, args: ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', 'harness/tests'] },
  {
    id: 'test:shared-lib',
    group: 2,
    cmd: PY,
    cwd: path.join(ROOT, 'shared', 'python'),
    args: quick
      ? ['-m', 'pytest', '-q', '-p', 'no:cacheprovider']
      : ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--cov=insurehub_common', '--cov-report=xml:coverage.xml', '--cov-report=term:skip-covered', '--cov-fail-under=85'],
  },
  {
    id: 'test:gateway',
    group: 2,
    cmd: nodeBin,
    cwd: path.join(ROOT, 'gateway'),
    args: [path.join(ROOT, 'node_modules', 'vitest', 'vitest.mjs'), 'run', ...(quick ? [] : ['--coverage'])],
  },
  {
    id: 'test:frontend',
    group: 2,
    cmd: nodeBin,
    cwd: path.join(ROOT, 'frontend'),
    args: [path.join(ROOT, 'node_modules', 'vitest', 'vitest.mjs'), 'run', ...(quick ? [] : ['--coverage'])],
  },
  {
    id: 'build:frontend',
    group: 4,
    full: true,
    cmd: nodeBin,
    cwd: path.join(ROOT, 'frontend'),
    args: [path.join(ROOT, 'node_modules', 'vite', 'bin', 'vite.js'), 'build', '--logLevel', 'warn'],
  },
  {
    // RAG retrieval quality with the real embedding model (bge-small, local ONNX).
    id: 'eval:rag',
    group: 4,
    full: true,
    cmd: PY,
    cwd: path.join(ROOT, 'services', 'advisor-service'),
    args: ['-m', 'app.rag.eval', '--min-hit3', '0.88'],
  },
  {
    id: 'security:bandit',
    group: 4,
    full: true,
    cmd: venvTool('bandit'),
    args: ['-q', '-r', 'services', 'shared', '-c', 'pyproject.toml', '--severity-level', 'low'],
  },
  {
    id: 'security:pip-audit',
    group: 4,
    full: true,
    cmd: venvTool('pip-audit'),
    args: ['--progress-spinner', 'off', ...services.python_services.flatMap((s) => ['-r', `services/${s.name}/requirements.txt`])],
  },
  {
    id: 'security:npm-audit',
    group: 4,
    full: true,
    cmd: npmCmd,
    shell: process.platform === 'win32',
    args: ['audit', '--omit=dev', '--audit-level=high'],
  },
].filter((s) => !(quick && s.full)).filter((s) => !only || only.some((p) => s.id.startsWith(p)));

function summarize(stage, result) {
  const out = result.output.trim().split(/\r?\n/).filter(Boolean);
  if (stage.id.startsWith('test:')) {
    const line = [...out].reverse().find((l) => /\b(passed|failed|Tests)\b/.test(l));
    const cov = out.find((l) => /^TOTAL\s/.test(l) || /Statements\s*:/.test(l));
    return [line, cov && cov.replace(/\s+/g, ' ')].filter(Boolean).join(' | ');
  }
  if (stage.id === 'arch') return out[0] ?? '';
  if (stage.id === 'lint:format') return out.at(-1) ?? '';
  return result.code === 0 ? (out.at(-1) ?? 'ok') : (out.find((l) => /error|found|vulnerab|issue/i.test(l)) ?? out.at(-1) ?? '');
}

const results = [];
const groups = [...new Set(stages.map((s) => s.group))].sort((a, b) => a - b);
const t0 = Date.now();
console.log(dim(`verify: ${stages.length} stages${quick ? ' (quick)' : ''} using ${PY}\n`));

for (const g of groups) {
  const batch = stages.filter((s) => s.group === g);
  const done = await Promise.all(
    batch.map(async (s) => {
      const r = await run(s.cmd, s.args, { cwd: s.cwd ?? ROOT, shell: s.shell ?? false });
      const ok = r.code === 0;
      process.stdout.write(`${ok ? green('PASS') : red('FAIL')} ${s.id} ${dim(`(${(r.ms / 1000).toFixed(1)}s)`)}\n`);
      return { id: s.id, ok, ms: r.ms, code: r.code, detail: summarize(s, r), output: r.output };
    }),
  );
  results.push(...done);
}

const failed = results.filter((r) => !r.ok);
console.log(`\n${table(
  results.map((r) => [r.ok ? green('PASS') : red('FAIL'), r.id, `${(r.ms / 1000).toFixed(1)}s`, r.detail.slice(0, 110)]),
  ['status', 'stage', 'time', 'detail'],
)}\n`);

for (const f of failed) {
  console.log(red(`---- ${f.id} (exit ${f.code}) — last 40 lines ----`));
  console.log(f.output.trim().split(/\r?\n/).slice(-40).join('\n'));
  console.log('');
}

mkdirSync(path.join(ROOT, 'reports'), { recursive: true });
writeFileSync(
  path.join(ROOT, 'reports', 'verify.json'),
  JSON.stringify({ ok: failed.length === 0, quick, ms: Date.now() - t0, results: results.map(({ output, ...r }) => r) }, null, 2),
);

const verdict = failed.length === 0
  ? green(`VERIFY PASSED: ${results.length}/${results.length} stages in ${((Date.now() - t0) / 1000).toFixed(1)}s`)
  : red(`VERIFY FAILED: ${failed.length} of ${results.length} stages failed (${failed.map((f) => f.id).join(', ')})`);
console.log(verdict);
process.exit(failed.length === 0 ? 0 : 1);
