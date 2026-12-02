# ADR 0003 — Harness engineering for AI-assisted development

**Status:** Accepted

## Context
Much of this codebase is written and maintained with AI coding agents. Agents are only as reliable
as the feedback they get: unclear context produces plausible-but-wrong code, and missing checks let
it through.

## Decision
Treat the agent's environment (the "harness") as a product:

1. **Context** — `AGENTS.md` (tool-agnostic), `CLAUDE.md`, a per-service `CLAUDE.md`, ADRs, and
   `docs/api-contracts.md`. Short, factual, versioned with the code.
2. **Single source of truth** — `harness/services.json` lists every service; scripts and checks read it.
3. **Mechanical feedback** — one command, `npm run verify`, runs lint, architecture rules,
   tests with coverage, and security scans, and prints a compact pass/fail table an agent can act on.
4. **Architecture as code** — `harness/arch_check.py` turns the invariants in `AGENTS.md` into
   failing checks (cross-service imports, missing registry entries, hard-coded secrets, …).
5. **Guardrails** — Claude Code hooks block destructive commands and secret/db edits, and lint each
   edited Python file immediately.
6. **End-to-end proof** — `npm run smoke` drives the real buy-and-claim flow through the gateway.
7. **Reusable workflows** — slash commands and subagents encode recurring tasks.

See [`docs/harness.md`](../harness.md) for the details.

## Consequences
- + Agents get fast, specific, machine-checkable feedback; regressions surface in seconds.
- − The harness itself needs maintenance; any new invariant should land as a check, not just prose.
