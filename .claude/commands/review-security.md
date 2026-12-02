---
description: Security review of the current changes (or a named service) using the security-reviewer subagent
argument-hint: "[service-name | path]"
---
Use the `security-reviewer` subagent to review: $ARGUMENTS (if empty, review `git diff` against the
default branch; if not a git repo, review files changed in this session).

Give it this checklist and ask for findings ranked by severity with file:line and a concrete fix:
- AuthN/Z: every non-public route depends on `get_current_user`; ownership checks on reads/writes;
  admin-only actions use `require_admin`; `/internal/*` uses `require_internal_token`.
- Money: no price/amount accepted from clients (AGENTS.md invariant 3).
- Input validation: Pydantic constraints, `extra="forbid"` on write models, no raw SQL strings.
- Secrets: nothing hard-coded; nothing sensitive logged or echoed in errors.
- Payment: no PAN/CVV accepted or stored.
- Frontend: no `dangerouslySetInnerHTML`, redirects go through `safeNext`, tokens only in sessionStorage.
Then fix confirmed findings and run `npm run verify`.
