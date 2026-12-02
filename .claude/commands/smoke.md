---
description: Start the stack (if needed) and run the end-to-end smoke test through the gateway
---
1. Check `http://localhost:8080/api/health`. If it is not reachable, start the backend in the
   background with `node harness/dev.mjs --no-frontend` and wait until it prints
   "InsureHub is running".
2. Run `node harness/smoke.mjs`.
3. For any FAIL step, the message names the HTTP status and body. Find the owning service from the
   URL prefix (see `harness/services.json`), read that service's `CLAUDE.md`, and fix the cause.
4. Re-run until `SMOKE PASSED`, then report the step list. Stop any stack you started.
