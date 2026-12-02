# AGENTS.md — InsureHub

> Primary context for any AI coding agent (Claude Code, Codex, Cursor, …) working in this repo.
> Read this file fully before changing code. Keep it short, true, and up to date — if you change
> an invariant described here, update this file in the same change.

## 1. What this system is

InsureHub is an **insurance marketplace**: customers compare plans from many insurers
(health, term life, motor, travel), get instant premium quotes, buy a policy, pay for it,
and file claims. It is built as **7 FastAPI microservices (6 domain services + an AI advisor) + a Node.js API gateway + a React SPA**. The advisor uses Claude (Anthropic API) for a chat assistant and plan recommendations, with an offline fallback engine.

```
React SPA (Vite, :5173)
      │  /api/*
      ▼
API Gateway (Node/Express, :8080) ── rate limit, CORS, helmet, request-id, blocks /internal/*
      │
      ├── auth-service      :8001  /api/auth/*      users, password hashing, JWT issuing
      ├── catalog-service   :8002  /api/catalog/*   insurers, categories, plans (read-mostly)
      ├── quote-service     :8003  /api/quotes/*    pricing engine, comparison quotes
      ├── policy-service    :8004  /api/policies/*  policy lifecycle (PENDING_PAYMENT→ACTIVE→…)
      ├── payment-service   :8005  /api/payments/*  mock payment gateway, activates policies
      ├── claims-service    :8006  /api/claims/*    claim filing + admin review state machine
      └── advisor-service   :8007  /api/advisor/*   AI chat (Claude tool use), AI recommendations,
                                                        RAG over knowledge/*.md (hybrid search + citations)
```

Service-to-service calls (synchronous HTTP via `httpx`):

| Caller  | Callee  | Why |
|---------|---------|-----|
| quote   | catalog | fetch plans for a category to price them |
| policy  | quote   | re-read the quote server-side (never trust client prices) |
| payment | policy  | read amount due; activate policy via `/internal/*` after success |
| claims  | policy  | verify ownership, ACTIVE status and sum insured |
| advisor | catalog, quote, policy, claims | read-only tools for the AI (user's JWT forwarded) |

The single source of truth for service names/ports is [`harness/services.json`](harness/services.json).

## 2. Repo map

| Path | What lives there |
|------|------------------|
| `services/<name>-service/app/` | One FastAPI service. `main.py` (app factory), `routes.py`, `models.py` (SQLAlchemy), `schemas.py` (Pydantic), `clients.py` (outbound HTTP), domain modules |
| `services/<name>-service/tests/` | pytest suite for that service only |
| `shared/python/insurehub_common/` | Shared library: app factory, JWT auth deps, internal-token dep, request-id + JSON logging, HTTP client base. **No domain logic here.** |
| `gateway/` | Express API gateway (JavaScript, ESM). Tests with vitest + supertest |
| `frontend/` | React 18 SPA (JavaScript, Vite). Tests with vitest + Testing Library |
| `harness/` | Agent/dev harness: `verify.mjs`, `arch_check.py`, `smoke.mjs`, `dev.mjs`, `sonar.mjs` |
| `.claude/` | Claude Code harness: settings, guard hooks, slash commands, subagents |
| `docs/` | Architecture, ADRs, API contracts, security notes |

## 3. Commands (run from repo root)

| Goal | Command |
|------|---------|
| One-time setup | `npm run setup` (creates `.venv`, installs Python + Node deps) |
| Start everything locally | `npm run dev` (6 services + gateway + frontend, waits for health) |
| **Verify before you finish** | `npm run verify` (lint → architecture rules → all tests w/ coverage → security scans) |
| Fast inner loop | `npm run verify:quick` (lint + architecture + unit tests, no audits) |
| One service's tests | `.venv/Scripts/python -m pytest services/quote-service` (Windows) / `.venv/bin/python -m pytest …` |
| End-to-end smoke (stack must be running) | `npm run smoke` |
| SonarQube scan (Docker) | `npm run sonar:up` then `npm run sonar:scan` |
| Full stack in Docker | `docker compose up --build` |

**Definition of done for any change:** `npm run verify` passes, and if you touched a cross-service
flow, `npm run smoke` passes against a running stack. Do not claim success without running them.

## 4. Invariants (do not break)

1. **Service isolation.** A service never imports another service's code and never touches another
   service's database. Cross-service data goes over HTTP through that service's `clients.py`.
   Enforced by `harness/arch_check.py`.
2. **Database per service.** Each service owns `data/<service>.db` (SQLite locally, any SQLAlchemy URL
   via `DATABASE_URL`). No shared tables.
3. **Money is server-side.** Premiums are computed only by quote-service. policy-service and
   payment-service re-fetch amounts from the owning service; request bodies never carry a price.
4. **AuthN/Z.** auth-service issues HS256 JWTs (`sub`, `email`, `role`, `exp`). Every other service
   verifies tokens itself via `insurehub_common.auth` (defence in depth — the gateway is not trusted to
   authenticate). Resource reads/writes check ownership (`owner_id == user.id`) unless role is `admin`.
5. **Internal endpoints** live under `/internal/*`, require header `X-Internal-Token`, and are
   blocked at the gateway. Compare secrets with `hmac.compare_digest`.
6. **No card data.** payment-service never accepts or stores PAN/CVV. Only a method + mock token.
7. **State machines are explicit.** Policy and claim statuses change only through the transition
   tables in `policy-service/app/lifecycle.py` and `claims-service/app/workflow.py`.
8. **Every service** exposes `GET /health`, has a `Dockerfile`, a `tests/` folder, a `CLAUDE.md`, and an
   entry in `harness/services.json`, `docker-compose.yml`, `gateway/src/config.js`, and
   `sonar-project.properties`. `arch_check.py` fails if any is missing.
9. **AI is read-only and grounded.** advisor-service tools never buy, pay, cancel or approve;
   they run with the end user's token. Prices/plan names shown to users come from our services,
   never from model text (`_materialise` drops unknown offer ids). Only `app/llm.py` calls Claude;
   model `claude-opus-5-5`, no `temperature`, no forced `tool_choice`. AI failure must fall back to
   `app/fallback.py`, never surface a 500. Tests never call the real API.
10. **RAG answers are grounded and cited.** Knowledge questions are answered only from
    `services/advisor-service/knowledge/` passages passed as `search_result` blocks; off-topic
    questions return `found: false`. Retrieval changes must keep `python -m app.rag.eval` at
    hybrid hit@3 >= 0.88 (a verify stage). See `docs/rag.md`.
11. **Secrets** come from environment variables (see `.env.example`). Never commit real secrets; the
   dev defaults are deliberately marked `dev-only-…`.

## 5. Conventions

- Python 3.12+ (developed on 3.14), FastAPI, SQLAlchemy 2.0 typed ORM (`Mapped[...]`), Pydantic v2.
  Ruff for lint+format (config in `pyproject.toml`), line length 100.
- Route handlers stay thin: validate → call domain function → map to schema. Pure domain logic
  (pricing, lifecycle, workflow) lives in its own module and has unit tests without HTTP.
- Errors: raise `HTTPException` with a stable `detail` string; never leak stack traces or SQL.
- Tests: in-memory SQLite + `app.dependency_overrides` for DB and outbound clients. No network in
  unit tests. Name tests `test_<behaviour>`.
- JS: ESM, no TypeScript (project requirement). Gateway uses vitest+supertest; frontend uses vitest +
  Testing Library. Keep components small; API calls go through `frontend/src/api/client.js` only.
- IDs are UUID4 strings. Timestamps are timezone-aware UTC. Currency is INR; amounts are computed
  with `Decimal` in the pricing engine and stored/serialised as numbers rounded to 2 dp.

## 6. How to add or change things

- **New endpoint:** schema in `schemas.py` → domain logic → route in `routes.py` → tests → update
  `docs/api-contracts.md`.
- **New microservice:** use the `/new-service` slash command (it walks through every registry entry
  that `arch_check.py` requires).
- **Changing a cross-service contract:** update the callee, its tests, every caller's `clients.py` +
  fakes in tests, and `docs/api-contracts.md`, then run `npm run smoke`.

## 7. Security gates

SonarQube (quality gate), Bandit (Python SAST), pip-audit + npm audit (dependency CVEs) and the
architecture checker all run in `npm run verify` / CI. Details and how to read results:
[`docs/security.md`](docs/security.md). Treat a new Sonar *Vulnerability* or *Security Hotspot* as a
blocker, not a warning.
