# Harness engineering

The *harness* is everything around the code that lets a coding agent (or a new engineer) work
safely and quickly: context, tools, guardrails and feedback loops. See ADR 0003 for the rationale.

## 1. Context layer — what the agent knows

| File | Purpose |
|------|---------|
| `AGENTS.md` | Tool-agnostic briefing: system map, commands, invariants, conventions, how to extend |
| `CLAUDE.md` | Imports `AGENTS.md` + Claude Code specifics (hooks, commands, subagents) |
| `services/*/CLAUDE.md` | Local rules and contracts of each service, loaded when working there |
| `docs/architecture.md`, `docs/adr/*` | Why the system looks the way it does |
| `docs/api-contracts.md` | Endpoints and the cross-service fields other services rely on |
| `harness/services.json` | Machine-readable service registry — single source of truth |

Principle: context is short and *true*. Anything an agent must not break is also a check (below),
so stale prose cannot silently mislead.

## 2. Feedback layer — how the agent knows it is right

| Command | What it proves | Typical time |
|---------|----------------|--------------|
| PostToolUse hook | Every edited `.py` file passes ruff lint + format | < 1 s |
| `npm run verify:quick` | Lint, architecture rules, all unit/API tests | ~30 s |
| `npm run verify` | + coverage gates (85% per Python service), frontend build, Bandit, pip-audit, npm audit | ~75 s |
| `npm run smoke` | Real cross-service flow through the gateway incl. security probes (15 steps) | ~5 s |
| `npm run sonar:scan` | SonarQube quality gate, vulnerabilities, hotspots, bugs, coverage, duplication | ~8 min |

`verify.mjs` prints one table and, for failures only, the last 40 lines of output — enough for an
agent to act without drowning it in logs. Results are also written to `reports/verify.json`.

## 3. Architecture as code — `harness/arch_check.py`

| Rule | Enforces |
|------|----------|
| R1 | Registry ↔ disk: every service directory registered, ≥ 6 services |
| R2 | Required files per service; app built with `create_app` (uniform `/health`, logging, errors) |
| R3 | Service isolation: no cross-service imports, no reading another service's database |
| R4 | Shared library stays infrastructure-only |
| R5 | Registry consistency with gateway routes, docker-compose, Sonar config, router prefixes |
| R6 | Money is server-side: purchase/payment request models have no price fields and forbid extras |
| R7 | `/internal` routers require the internal token |
| R8 | No hard-coded secrets in source |

Each violation prints `problem` and `fix` lines written for an agent to act on.

## 4. Guardrails — `.claude/`

- `hooks/guard_shell.py` (PreToolUse: Bash/PowerShell): blocks `rm -rf /`, force-push, `reset --hard`,
  `--no-verify`, Docker volume pruning, destructive SQL, `curl | sh`, reading `.env`, dumping env.
- `hooks/guard_files.py` (PreToolUse: Edit/Write): blocks edits to `.env`, databases, `data/`,
  vendored/generated dirs, lockfiles, key files, and content that looks like real credentials.
- `hooks/post_edit_check.py` (PostToolUse): ruff on the edited file; problems are fed back at once.
- `settings.json` permissions: pre-approve the safe feedback commands; deny reading `.env`.

All hooks are unit-tested in `harness/tests/test_harness.py`, which `verify` runs.

## 5. Reusable workflows

Slash commands (`.claude/commands`): `/verify`, `/smoke`, `/sonar-scan`, `/review-security`,
`/new-service`. Subagents (`.claude/agents`): `service-builder`, `test-engineer`,
`security-reviewer` (read-only).

## 6. Extending the harness

When you discover a new invariant: write it in `AGENTS.md` **and** add a rule to `arch_check.py`
(with a test in `harness/tests`). When an agent repeatedly makes the same mistake, prefer a check or
hook over more prose.
