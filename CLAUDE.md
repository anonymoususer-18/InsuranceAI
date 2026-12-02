@AGENTS.md

# Claude Code specifics

- The harness in `.claude/` is active in this repo:
  - **Guard hooks** block destructive shell commands and edits to secrets/databases
    (`.claude/hooks/guard_shell.py`, `.claude/hooks/guard_files.py`).
  - **Post-edit hook** runs `ruff check` + `ruff format --check` on every Python file you edit and
    feeds problems back to you. Fix them before moving on.
  - Slash commands: `/verify`, `/new-service`, `/smoke`, `/sonar-scan`, `/review-security`.
  - Subagents: `service-builder` (implements a change inside one service), `test-engineer`
    (writes/strengthens tests), `security-reviewer` (read-only OWASP-style review).
- Work inside one service at a time when possible; each service has its own `CLAUDE.md` with its
  local rules — read it before editing that service.
- Before saying a task is finished, run `npm run verify` (or `/verify`) and report the summary table
  it prints. If something fails, say so — do not paper over it.
- Prefer `npm run verify:quick` while iterating; run the full `npm run verify` at the end.
