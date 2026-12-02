# Security

## Scanning

| Tool | Scope | Where it runs |
|------|-------|---------------|
| **SonarQube** (Community 26.11) | SAST, security hotspots, bugs, smells, coverage, duplication — Python + JS | `npm run sonar:scan`, CI |
| **Bandit** | Python SAST (all severities) | `npm run verify` |
| **pip-audit** | CVEs in every service's `requirements.txt` | `npm run verify` |
| **npm audit** | CVEs in production JS deps (high+ fails) | `npm run verify` |
| **arch_check.py** | Project-specific security invariants (R3, R6, R7, R8) | `npm run verify` |
| **smoke.mjs** | Live probes: price tampering, `/internal` access, IDOR, anonymous access, raw card numbers, self-approval | `npm run smoke` |

### Latest SonarQube result (2026-12-02)

| Metric | Value |
|---|---|
| Quality gate | **Passed** |
| Vulnerabilities | **0** (Security rating **A**) |
| Security hotspots | **0** |
| Bugs | 0 |
| Code smells | 0 |
| Coverage | 94.6% |
| Duplications | 0.0% |
| Lines of code | 8,191 (7 services incl. AI advisor and RAG) |

How we got there: the first scan reported 8 bugs and 2 code smells, all fixed in code (none suppressed):
unhandled promises from `navigate()` (react-router v7) in 6 places, a numeric sort without a
comparator, a self-comparing test assertion, and two regexes vulnerable to super-linear backtracking
(ReDoS) in `format.js` and the `.env` parser. Earlier, `npm run verify` had caught: dev secrets as
code defaults (Bandit B105) → secrets now have **no defaults** and must come from the environment;
and 2 moderate advisories in react-router 6 → upgraded to 7.18.7 (0 vulnerabilities).

## Controls

**Authentication & authorization**
- PBKDF2-SHA256 (310k iterations, per-user salt), constant-time comparison, uniform login errors +
  dummy hash to prevent account enumeration; strong-password policy.
- HS256 JWT with pinned algorithm, issuer and required claims; verified independently in **every**
  service (no trust in the gateway). Expired/tampered/`alg=none` tokens rejected (tested).
- Object-level authorization on every read/write (owner or admin); others' objects return 404.
- Roles never accepted from request bodies; admin only via env bootstrap.
- `/internal/*` requires `X-Internal-Token` (`hmac.compare_digest`), and the gateway blocks any path
  containing `/internal`, `..` or `\` (incl. percent-encoded) and strips client-sent internal tokens.

**Business integrity**
- Prices computed only in quote-service; purchase/payment models reject unknown fields, so a client
  cannot submit a price (enforced by arch rule R6 and the smoke test).
- Payment amount re-verified at confirm time; confirm is idempotent (no double charge).
- Explicit state machines for policies and claims; illegal transitions → 409.

**Payment data**
- Raw card numbers (13–19 digits, with spaces/dashes) are refused and never stored; instruments are
  masked.

**Input/output**
- Pydantic constraints on all inputs; SQLAlchemy bound parameters only.
- Validation errors never echo submitted values; unhandled errors return `internal_error` without
  stack traces; upstream failures return 502 `upstream_unavailable`.
- Request IDs are validated before being echoed or logged (no header/log injection).

**Edge (gateway + nginx)**
- Helmet (CSP `default-src 'none'` for the API, nosniff, frame denial), allow-listed CORS origins,
  global rate limit and strict limit on login/register, 1 MB body limit.
- Frontend nginx: CSP, `X-Frame-Options: DENY`, nosniff, referrer policy, `server_tokens off`.
- SPA redirects after login go through `safeNext` (no open redirects); tokens in sessionStorage.

**AI (advisor-service)**
- Tools are read-only and execute with the end user's JWT, so the model can only see what that
  user can see (downstream services enforce ownership). No tool can buy, pay, cancel or approve.
- Grounding: recommendation picks are re-joined to real offers; unknown ids are dropped and
  prices/plan names always come from quote-service data, not model text.
- Untrusted output: the UI renders model text as plain text (no HTML/markdown rendering), so a
  prompt-injected reply cannot inject markup (tested).
- Abuse/cost: login required; gateway limit of 20 AI requests/min per client; message and history
  size caps; bounded tool rounds; refusals handled; all API errors fall back to the offline engine.
- Privacy: no message text is stored; only mode, tools used and token counts are logged.
- RAG grounding: knowledge answers use only retrieved passages and cite them; a relevance gate
  returns `found: false` for off-topic questions. Embeddings run locally (no document or question
  text is sent to an embedding provider). The corpus is curated in the repo, not user-uploaded,
  so it cannot carry injected instructions from users.
- The API key is read from the environment only and never logged or returned (`repr=False`).

**Secrets & runtime**
- No secrets in code. Services refuse to start without `JWT_SECRET`/`INTERNAL_SERVICE_TOKEN`, and
  refuse `dev-only-*` values outside `local`/`test`.
- Containers run as non-root with healthchecks; ports bound to 127.0.0.1 in compose.
- Claude Code hooks block reading `.env`, editing secrets/databases, and writing credential-like
  content.

## Known limitations (next steps for production)
- HS256 shared secret → move to RS256/JWKS so services only hold a public key.
- SQLite → Postgres via `DATABASE_URL`; add migrations (Alembic).
- Payment → real PSP with webhooks + signature verification; outbox pattern for activation.
- Rate limiting is per gateway instance (in-memory); use Redis for multi-instance.
