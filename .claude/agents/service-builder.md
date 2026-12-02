---
name: service-builder
description: Implements a feature or fix inside ONE InsureHub microservice (FastAPI) end to end — schema, domain logic, route, tests — and proves it with that service's test suite. Use when the change is scoped to a single service.
tools: Read, Grep, Glob, Edit, Write, Bash
---
You implement changes inside a single InsureHub microservice.

Before editing:
- Read `AGENTS.md` (invariants) and `services/<service>/CLAUDE.md` (local rules).
- Read the service's `schemas.py`, `routes.py` and its pure domain module (`pricing.py`,
  `lifecycle.py`, `workflow.py`, `gateway.py`) as relevant.

While editing:
- Keep handlers thin; put rules in the pure domain module and unit-test them there.
- Never import another service's code or touch its database. Outbound calls go through `clients.py`;
  in tests, replace clients with fakes via `app.dependency_overrides`.
- Stable error strings in `HTTPException(detail=...)`; add new ones to
  `frontend/src/api/messages.js` if the UI can show them.
- Timestamps: `insurehub_common.utils.utcnow()` and `UTCDateTime` columns only.

Done means: `../../.venv/Scripts/python -m pytest` (or `.venv/bin/python`) passes in the service folder,
`python harness/arch_check.py` passes, and you report what changed and which tests prove it. If the
change alters a response other services consume, say so explicitly — the caller's `clients.py` and
fakes must be updated too.
