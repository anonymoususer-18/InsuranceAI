#!/usr/bin/env node
// SonarQube scan + security report, fully automated against a local SonarQube (docker-compose.sonar.yml).
//
//   node harness/sonar.mjs               run tests (coverage) -> scan -> report
//   node harness/sonar.mjs --skip-tests  reuse existing coverage reports
//   node harness/sonar.mjs --report-only fetch results of the last analysis
//
// Steps: wait for server -> ensure admin password -> mint a short-lived analysis token ->
// remap coverage paths for the containerised scanner -> docker run sonar-scanner-cli ->
// pull quality gate, measures, vulnerabilities, bugs and security hotspots via the Web API ->
// write reports/sonar-report.{json,md} -> revoke the token.
// Exit code 1 if the quality gate fails or any open VULNERABILITY exists.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';

import { ROOT, dim, green, loadDotEnv, nodeBin, red, run, services, sleep, table } from './lib.mjs';

const args = process.argv.slice(2);
const env = { ...loadDotEnv(), ...process.env };
const HOST = env.SONAR_HOST_URL ?? 'http://localhost:9000';
const SCANNER_HOST = env.SONAR_SCANNER_HOST_URL ?? HOST.replace(/localhost|127\.0\.0\.1/, 'host.docker.internal');
const NEW_ADMIN_PASSWORD = env.SONAR_ADMIN_PASSWORD ?? 'dev-only-Sonar@Admin123';
const PROJECT = 'insurehub';

const basic = (user, pass) => `Basic ${Buffer.from(`${user}:${pass}`).toString('base64')}`;
let authHeader = '';

async function api(method, pathname, params = {}, auth = authHeader) {
  const url = new URL(pathname, HOST);
  const body = method === 'POST' ? new URLSearchParams(params) : undefined;
  if (method === 'GET') Object.entries(params).forEach(([k, v]) => url.searchParams.set(k, v));
  const res = await fetch(url, { method, headers: auth ? { Authorization: auth } : {}, body });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  return { status: res.status, data };
}

async function waitForServer() {
  const deadline = Date.now() + 5 * 60_000;
  process.stdout.write(dim(`Waiting for SonarQube at ${HOST} `));
  while (Date.now() < deadline) {
    try {
      const { data } = await api('GET', '/api/system/status', {}, '');
      if (data?.status === 'UP') {
        process.stdout.write(green(`UP (v${data.version})\n`));
        return;
      }
    } catch {
      /* not listening yet */
    }
    process.stdout.write('.');
    await sleep(3000);
  }
  throw new Error('SonarQube did not come up. Run `npm run sonar:up` and check `docker logs insurehub-sonarqube`.');
}

async function authenticate() {
  for (const pass of [NEW_ADMIN_PASSWORD, 'admin']) {
    const res = await api('GET', '/api/users/current', {}, basic('admin', pass));
    if (res.status === 200 && res.data?.isLoggedIn) {
      authHeader = basic('admin', pass);
      if (pass === 'admin') {
        // First boot: rotate the default password (SonarQube forces this anyway).
        const change = await api('POST', '/api/users/change_password', { login: 'admin', previousPassword: 'admin', password: NEW_ADMIN_PASSWORD });
        if (change.status >= 300) throw new Error(`could not change default admin password: ${JSON.stringify(change.data)}`);
        authHeader = basic('admin', NEW_ADMIN_PASSWORD);
        console.log(dim('Rotated default SonarQube admin password (SONAR_ADMIN_PASSWORD).'));
      }
      return;
    }
  }
  throw new Error('Cannot authenticate to SonarQube as admin. Set SONAR_ADMIN_PASSWORD to the current admin password.');
}

async function mintToken() {
  const name = `harness-${Date.now()}`;
  const res = await api('POST', '/api/user_tokens/generate', { name });
  if (res.status !== 200) throw new Error(`token generation failed: ${JSON.stringify(res.data)}`);
  return { name, token: res.data.token };
}

/** Coverage files contain host paths; the scanner runs in a container with the repo at /usr/src. */
function normaliseCoverage() {
  const toRepoRel = (p) => path.relative(ROOT, p).split(path.sep).join('/');
  let fixed = 0;
  const pyReports = [
    ...services.python_services.map((s) => path.join(ROOT, 'services', s.name, 'coverage.xml')),
    path.join(ROOT, 'shared', 'python', 'coverage.xml'),
  ];
  for (const file of pyReports.filter(existsSync)) {
    const xml = readFileSync(file, 'utf8').replace(/<source>([^<]+)<\/source>/g, (_m, src) => {
      const abs = path.isAbsolute(src) ? src : path.resolve(path.dirname(file), src);
      fixed += 1;
      return `<source>/usr/src/${toRepoRel(abs)}</source>`;
    });
    writeFileSync(file, xml);
  }
  for (const pkg of ['gateway', 'frontend']) {
    const file = path.join(ROOT, pkg, 'coverage', 'lcov.info');
    if (!existsSync(file)) continue;
    const lcov = readFileSync(file, 'utf8').replace(/^SF:(.+)$/gm, (_m, p) => {
      const abs = path.isAbsolute(p) ? p : path.resolve(ROOT, pkg, p);
      fixed += 1;
      return `SF:${toRepoRel(abs)}`;
    });
    writeFileSync(file, lcov);
  }
  return fixed;
}

async function scan(token) {
  const result = await run(
    'docker',
    [
      'run', '--rm',
      '--add-host', 'host.docker.internal:host-gateway',
      '-e', `SONAR_HOST_URL=${SCANNER_HOST}`,
      '-e', `SONAR_TOKEN=${token}`,
      '-v', `${ROOT}:/usr/src`,
      'sonarsource/sonar-scanner-cli:latest',
      '-Dsonar.scm.disabled=true',
      '-Dsonar.working.directory=/usr/src/.scannerwork',
    ],
    { timeoutMs: 20 * 60_000 },
  );
  const lines = result.output.split(/\r?\n/);
  const interesting = lines.filter((l) => /ERROR|WARN.*(coverage|report)|QUALITY GATE|ANALYSIS SUCCESSFUL|EXECUTION (SUCCESS|FAILURE)|Total time/i.test(l));
  console.log(dim(interesting.slice(-25).join('\n')));
  return result;
}

async function fetchAll(endpoint, params, key) {
  const items = [];
  for (let page = 1; page <= 20; page += 1) {
    const { data } = await api('GET', endpoint, { ...params, ps: '100', p: String(page) });
    const batch = data?.[key] ?? [];
    items.push(...batch);
    const total = data?.paging?.total ?? data?.total ?? 0;
    if (items.length >= total || batch.length === 0) break;
  }
  return items;
}

async function collectReport() {
  const gate = (await api('GET', '/api/qualitygates/project_status', { projectKey: PROJECT })).data?.projectStatus;
  const metricKeys = ['ncloc', 'coverage', 'bugs', 'vulnerabilities', 'security_hotspots', 'code_smells', 'duplicated_lines_density', 'reliability_rating', 'security_rating', 'sqale_rating', 'security_review_rating'];
  const measures = Object.fromEntries(
    ((await api('GET', '/api/measures/component', { component: PROJECT, metricKeys: metricKeys.join(',') })).data?.component?.measures ?? []).map((m) => [m.metric, m.value]),
  );
  const issueFields = (i) => ({ type: i.type, severity: i.severity, impacts: i.impacts, rule: i.rule, file: i.component.replace(`${PROJECT}:`, ''), line: i.line, message: i.message });
  const vulnerabilities = (await fetchAll('/api/issues/search', { componentKeys: PROJECT, types: 'VULNERABILITY', resolved: 'false' }, 'issues')).map(issueFields);
  const bugs = (await fetchAll('/api/issues/search', { componentKeys: PROJECT, types: 'BUG', resolved: 'false' }, 'issues')).map(issueFields);
  const smells = (await fetchAll('/api/issues/search', { componentKeys: PROJECT, types: 'CODE_SMELL', resolved: 'false' }, 'issues')).map(issueFields);
  const hotspots = (await fetchAll('/api/hotspots/search', { projectKey: PROJECT }, 'hotspots')).map((h) => ({
    status: h.status,
    resolution: h.resolution,
    probability: h.vulnerabilityProbability,
    category: h.securityCategory,
    rule: h.ruleKey,
    file: h.component.replace(`${PROJECT}:`, ''),
    line: h.line,
    message: h.message,
  }));
  return { generatedAt: new Date().toISOString(), host: HOST, dashboard: `${HOST}/dashboard?id=${PROJECT}`, gate, measures, vulnerabilities, bugs, hotspots, codeSmells: smells };
}

const RATING = { '1.0': 'A', '2.0': 'B', '3.0': 'C', '4.0': 'D', '5.0': 'E' };

function writeReports(report) {
  mkdirSync(path.join(ROOT, 'reports'), { recursive: true });
  writeFileSync(path.join(ROOT, 'reports', 'sonar-report.json'), JSON.stringify(report, null, 2));
  const m = report.measures;
  const toReview = report.hotspots.filter((h) => h.status === 'TO_REVIEW');
  const md = [
    `# SonarQube report — InsureHub`,
    ``,
    `Generated ${report.generatedAt} · [dashboard](${report.dashboard})`,
    ``,
    `**Quality gate: ${report.gate?.status ?? 'UNKNOWN'}**`,
    ``,
    `| Metric | Value |`,
    `|---|---|`,
    `| Lines of code | ${m.ncloc ?? '—'} |`,
    `| Coverage | ${m.coverage ?? '—'}% |`,
    `| Duplications | ${m.duplicated_lines_density ?? '—'}% |`,
    `| Vulnerabilities | ${m.vulnerabilities ?? '—'} (security rating ${RATING[m.security_rating] ?? '—'}) |`,
    `| Security hotspots | ${m.security_hotspots ?? '—'} (${toReview.length} to review; review rating ${RATING[m.security_review_rating] ?? '—'}) |`,
    `| Bugs | ${m.bugs ?? '—'} (reliability ${RATING[m.reliability_rating] ?? '—'}) |`,
    `| Code smells | ${m.code_smells ?? '—'} (maintainability ${RATING[m.sqale_rating] ?? '—'}) |`,
    ``,
    `## Vulnerabilities (${report.vulnerabilities.length})`,
    ...(report.vulnerabilities.length ? report.vulnerabilities.map((v) => `- **${v.severity}** \`${v.file}:${v.line ?? ''}\` — ${v.message} (${v.rule})`) : ['None.']),
    ``,
    `## Security hotspots (${report.hotspots.length})`,
    ...(report.hotspots.length ? report.hotspots.map((h) => `- [${h.status}${h.resolution ? `/${h.resolution}` : ''}] **${h.probability}** ${h.category} \`${h.file}:${h.line ?? ''}\` — ${h.message}`) : ['None.']),
    ``,
    `## Bugs (${report.bugs.length})`,
    ...(report.bugs.length ? report.bugs.map((b) => `- **${b.severity}** \`${b.file}:${b.line ?? ''}\` — ${b.message} (${b.rule})`) : ['None.']),
    ``,
    `## Code smells (${report.codeSmells.length})`,
    ...report.codeSmells.slice(0, 50).map((s) => `- ${s.severity} \`${s.file}:${s.line ?? ''}\` — ${s.message} (${s.rule})`),
    report.codeSmells.length > 50 ? `- … ${report.codeSmells.length - 50} more in sonar-report.json` : '',
  ].join('\n');
  writeFileSync(path.join(ROOT, 'reports', 'sonar-report.md'), `${md}\n`);
}

// ------------------------------------------------------------------ main
await waitForServer();
await authenticate();

let token;
if (!args.includes('--report-only')) {
  if (!args.includes('--skip-tests')) {
    console.log(dim('Running tests with coverage (harness/verify.mjs --only test)…'));
    const tests = await run(nodeBin, [path.join(ROOT, 'harness', 'verify.mjs'), '--only', 'test'], { timeoutMs: 15 * 60_000 });
    if (tests.code !== 0) {
      console.log(tests.output.split(/\r?\n/).slice(-30).join('\n'));
      console.log(red('Tests failed — fix them before scanning.'));
      process.exit(1);
    }
  }
  console.log(dim(`Normalised ${normaliseCoverage()} coverage path entries for the scanner container.`));
  token = await mintToken();
  console.log(dim(`Scanning with sonar-scanner-cli → ${SCANNER_HOST} …`));
  try {
    const result = await scan(token.token);
    if (!/EXECUTION SUCCESS|ANALYSIS SUCCESSFUL/.test(result.output) && result.code !== 0 && !/QUALITY GATE STATUS: FAILED/.test(result.output)) {
      console.log(result.output.split(/\r?\n/).slice(-40).join('\n'));
      throw new Error(`scanner failed (exit ${result.code})`);
    }
  } finally {
    await api('POST', '/api/user_tokens/revoke', { name: token.name });
  }
}

const report = await collectReport();
writeReports(report);
const m = report.measures;
console.log(`\n${table(
  [
    ['Quality gate', report.gate?.status === 'OK' ? green('PASSED') : red(report.gate?.status ?? 'UNKNOWN')],
    ['Vulnerabilities', m.vulnerabilities],
    ['Security hotspots', `${m.security_hotspots} (${report.hotspots.filter((h) => h.status === 'TO_REVIEW').length} to review)`],
    ['Security rating', RATING[m.security_rating]],
    ['Bugs', m.bugs],
    ['Code smells', m.code_smells],
    ['Coverage', `${m.coverage}%`],
    ['Duplications', `${m.duplicated_lines_density}%`],
    ['Lines of code', m.ncloc],
  ],
  ['metric', 'value'],
)}\n`);
console.log(dim(`Reports: reports/sonar-report.md, reports/sonar-report.json · Dashboard: ${report.dashboard}`));

const failed = report.gate?.status !== 'OK' || Number(m.vulnerabilities) > 0;
console.log(failed ? red('SONAR: FAILED (quality gate or open vulnerabilities)') : green('SONAR: PASSED'));
process.exit(failed ? 1 : 0);
