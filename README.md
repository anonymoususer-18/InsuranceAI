# InsureHub

An insurance marketplace: compare health, term-life, car and travel plans from multiple
(fictional) insurers, get instant quotes with transparent premium breakdowns, buy a policy, pay,
and file and track claims.

**AI:** "Hub", a chat assistant that answers insurance questions, prices plans and looks up
your policies and claims, plus personalised plan recommendations, both powered by Claude
(`claude-opus-5-5`) via tool use and structured outputs. Without an API key it runs a built-in
rule-based engine, so the app always works.

**RAG:** a Help Centre and the chat assistant answer coverage, claims, tax and platform questions
from 12 policy wordings and guides, with numbered citations. Retrieval is hybrid (BM25 + local
bge-small embeddings, weighted RRF) and evaluated on 47 labelled questions; see
[docs/rag.md](docs/rag.md).

**Stack:** 7 FastAPI microservices (6 domain + AI advisor) · Node.js/Express API gateway · React (Vite) SPA ·
SQLite per service · SonarQube + Bandit + pip-audit + npm audit · Docker Compose.

```
React SPA ─▶ Gateway :8080 ─┬─▶ auth :8001      users, JWT
                            ├─▶ catalog :8002   insurers & plans
                            ├─▶ quote :8003     pricing engine ──▶ catalog
                            ├─▶ policy :8004    policy lifecycle ──▶ quote
                            ├─▶ payment :8005   mock payments ──▶ policy (activate)
                            ├─▶ claims :8006    claims workflow ──▶ policy
                            └─▶ advisor :8007   AI chat + recommendations ──▶ Claude API,
                                                catalog, quote, policy, claims (read-only)
```

## Quick start (local, no Docker)

Requires Python 3.12+ and Node 20+.

```bash
npm run setup     # .venv + Python deps, npm workspaces, .env from .env.example
npm run verify    # lint, architecture rules, tests + coverage, build, security audits
npm run dev       # starts all 7 services + gateway + frontend and waits for health
npm run smoke     # (second terminal) 19-step end-to-end test through the gateway
```

Open http://localhost:5173. Admin login (claims desk): `admin@example.com` / `dev-only-Admin@12345`.
Demo payments: UPI `demo@okbank` succeeds, `decline@okbank` is declined; saved card
`tok_visa_success` / `tok_visa_fail`.

## Enable the AI (Claude)

```bash
# local: put it in .env (never commit it)            # Docker: export it before compose up
ANTHROPIC_API_KEY=sk-ant-...                          export ANTHROPIC_API_KEY=sk-ant-...
```

Restart the stack. `GET /api/advisor/status` (and the badge in the chat panel) shows
`AI · Claude` instead of `Basic mode`. Admins can see calls and token usage at
`GET /api/advisor/usage`.

## Docker

```bash
docker compose up --build        # UI http://localhost:3000, API http://localhost:8080
npm run smoke                    # works against the containers too
```

## SonarQube

```bash
npm run sonar:up      # local SonarQube Community (first boot ~2 min)
npm run sonar:scan    # tests with coverage → scan → quality gate + security report
```

The report lands in `reports/sonar-report.md`; dashboard at http://localhost:9000. See
[docs/security.md](docs/security.md) for the latest results and the security controls.

## Working with AI agents (harness)

This repo is set up for agent-assisted development — see [AGENTS.md](AGENTS.md) (start here),
[CLAUDE.md](CLAUDE.md) and [docs/harness.md](docs/harness.md): context files, an architecture
checker that enforces the invariants, a single `verify` command, guard hooks, slash commands
(`/verify`, `/smoke`, `/sonar-scan`, `/review-security`, `/new-service`) and subagents.

## Repo layout

| Path | Contents |
|------|----------|
| `services/` | `auth`, `catalog`, `quote`, `policy`, `payment`, `claims` FastAPI services |
| `shared/python/insurehub_common` | infrastructure shared by services (no domain logic) |
| `gateway/` | Express API gateway |
| `frontend/` | React SPA |
| `harness/` | verify, arch check, dev launcher, smoke test, Sonar automation |
| `.claude/` | Claude Code settings, hooks, commands, subagents |
| `docs/` | architecture, ADRs, API contracts, security, harness |
